"""The SprigCast API: SprigCast's own control language, in its own words.

Connect a WebSocket to ws://127.0.0.1:<port>/sprigcast (the port in Settings → Connections).

    server → {"hello": {"app": "SprigCast", "version": "0.1.0", "api": 1, "auth": {"salt": "…", "challenge": "…"}}}
    app    → {"auth": "<answer>", "events": ["bloom", "sound"]}       # auth only when a password is set
    server → {"welcome": {"api": 1, "events": ["bloom", "sound"]}}
    app    → {"pair": "123456", "name": "Stream Deck"}                # instead of auth: the code from Pair a device
    server → {"paired": {"key": "sc_…", "name": "Stream Deck"}}      # then welcome; use the key as the password
    app    → {"id": "7", "do": "bloom.show", "bloom": "BRB", "shape": "both"}
    server → {"id": "7", "ok": true, "result": {...}}
             {"id": "7", "ok": false, "error": {"code": "not_found", "message": "No bloom called 'BRB'."}}
    server → {"event": "bloom.shown", "bloom": "BRB", "shape": "horizontal", ...}

The answer to the password challenge is the same as obs-websocket's, so client libraries can reuse it:
base64(sha256(base64(sha256(password + salt)) + challenge)).

Words: a bloom is a show you put on air; a sprig is a reusable part placed inside blooms (with
optional Live states); an item is one thing inside a bloom or sprig; a sound is anything in the mixer;
a place is somewhere you stream to; a shape is a canvas (horizontal, vertical). Things are named by
name or id. Every action that changes a bloom takes shape: "both" (default) or one shape.

"app.actions" lists every action with its fields, so plugins can build menus without hard-coding.
The OBS-compatible door (control/api.py) is frozen: new features land here.
"""

from __future__ import annotations

import copy
import json
import logging
import math
import re
import secrets
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

from sprigcast import __version__, build_label
from sprigcast.control.protocol import Close, Sleep, auth_string
from sprigcast.control.places import find_place, place_names, place_state
from sprigcast.control.who import sound_changed
from sprigcast.core.scene import MOVE_EASINGS, MOVE_UNMATCHED, PART_KIND, TRANSITION_KINDS, Filter, Scene, SceneItem, SourceConfig, new_filter_id

log = logging.getLogger(__name__)

API_VERSION = 0  # 0 = preview: names and fields may still change. 1 once it settles.
# What this SprigCast can do, for apps to check (app.info "features") instead of guessing from answers' shapes.
# Names are only ever added, never removed or renamed.
FEATURES = (
    "bloom.new",           # bloom.new, bloom.remove, source.new, item.add
    "places.status",       # stream.status places, place.start, place.stop
    "youtube.viewers",     # youtube.viewers: how many watch on YouTube while live there
    "viewers.counts",      # viewers.counts: how many watch on YouTube, Twitch and Kick while live there
    "screenshot.source",   # screenshot.take with source or bloom
    "away.mode",           # away.start, away.back, away.toggle, away.set, away.status; away.changed events
    "phone.anywhere",      # Control From Anywhere: phone.anywhere gives a paired phone its secret (home network only)
    "phone.needs",         # Needs You from a phone: needs.list, needs.allow, needs.skip and the needs.changed event
    "chat.unban",          # chat.unban undoes a chat.ban (chat.ban answers banId on YouTube)
    "phone.handoff",       # move the stream to the phone: handoff.start (held; dry: true tests it) and handoff.cancel
    "phone.handoff.youtube",  # handoff.start answers youtube {broadcastId, streamId}: the phone joins that broadcast
    "details.youtubeLive",  # details.get youtubeLive: YouTube shows the stream live now (waiting is then false)
    "plugins.enabled",     # plugins.list: id, enabled, store plugins not added
    "plugin.missing",      # plugin_missing error
    "effects.autoend",     # hide.*, roll.spin, freeze.* end by themselves after seconds (1-600); a new call restarts the time
    "source.rotate",
    "start.warnings",      # stream.start / record.start answer doctor_warnings, force: true goes ahead
    "canvas.size",         # app.info canvases: id, width, height, fps, enabled
    "item.scale_xy",       # item.place scale_x / scale_y
    "events.effect",       # effect.ended
    "events.plugins",      # plugins.changed
    "events.lists",        # sources.changed, items.changed
    "notfound.what",       # not_found errors carry what and name
    "page.api",            # Web page sources: window.sprigcast (app, version, visible, bloom...) and its events
    "effects.freeze",      # freeze.start / freeze.stop / freeze.toggle (Freeze plugin), effect.ended "freeze.start"
    "record.pause",        # record.pause / resume / toggle_pause / chapter, record.status paused, record.paused event
    "place.bandwidth_test",  # place.set bandwidth_test (Twitch test mode); places.list says it where there is one
    "place.bitrate",  # place.set bitrateKbps (500-50000, as the window allows), for the next Go live
    "screenshot.bloom_off_air",  # screenshot.take {bloom, shape}: any bloom on its canvas without putting it on air
    "item.place_full",     # item.place crop, bounds, bounds_width/height, bounds_align, align
    "item.edit",           # item.lock, item.remove, item.duplicate, source.remove, source.refresh
    "groups",              # group.make / group.ungroup; group.* (groups.list) name the sprig.* actions
    "edit.undo",           # edit.undo / edit.redo; {"steps", "one_step": true}: all or none, one undo step
    "steps.dry_run",       # {"steps", "dry_run": true}: nothing kept; answers the layouts and overlaps it would make
    "events.item_moved",   # item.moved when something is moved, sized, cropped or turned
    "filters.share",       # a placed sprig's filters follow on its other canvases; filters.share, filters.list same_on_both_canvases
    "layout.get",          # layout.get: every item's place, crop, bounds, source size and canvas box; flat, overlaps
    "source.state",        # source.get loaded, state ("capturing 1920x1080"), size, cameraSize, asleep
    "places.size",         # places.list size [w, h], fps, and enhanced where the service has it
    "events.place_changed",  # place.changed: one place started, dropped, is trying again, came back or stopped
    "places.names",  # places take their name ("Twitch (horizontal)") as well as their id; places.list fullName, state
    "source.id_aliases",  # a source answers to its id with its kind's older or newer prefix too (camera-3, capture-3)
    "clip.save_note",  # clip.save answers clip, and a note when no clip was saved
    "screenshot.bloom_id",  # screenshot.take: every canvas or bloom picture says bloom and bloomId (null: nothing on air there)
    "screenshot.skipped",  # screenshot.take {bloom}: every shape it's in, skipped names a shape left out; canvas pictures are on black
    "places.ready",        # places.list name, ready, problem ("Needs a stream key"): why a place can't go live yet
    "app_audio.pids",      # app_audio settings pids: [process id, ...] catches those processes' trees instead of apps
    "sprig.remove",        # sprig.remove: a sprig in every shape; sounds always stay
    "sprig.link",          # sprig.link, sprig.unlink, sprig.join: one sprig in many places (same things, own placing)
    "app.protocol",        # app.protocol and /api/protocol.json: every action's typed fields, events, errors
    "events.by_name",      # events takes single events by name ("place.changed"); welcome lists unknown ones
    "errors.field",        # bad_request (and a taken name's busy) errors carry field and reason
    "steps.ids",           # a step's own id comes back with its answer
    "fields.camelCase",    # every snake_case field also answers to its camelCase spelling (scaleX, dryRun)
    "fields.ids",          # bloomId, sprigId, sourceId, itemId, soundId, mediaId, filterId, placeId: only an id
    "actions.toggles",     # sound.toggle, media.toggleLoop, item.toggleLock, camera.toggle
    "actions.aliases",     # record.togglePause, filter.share: newer names for record.toggle_pause, filters.share
    "api.v1",              # "api": 1 in the first message: data envelope, camelCase answers and events, set needs value
    "sound.monitor",       # sound.monitor (off, on, only); sounds.list and sound.changed carry monitor
    "app.optimize",        # app.optimize opens Optimize without holding the answer; optimize.finished when it closes
    "app.checkUpdates",    # app.checkUpdates: available, version, current; the update pop-up shows when one is out
    "sound.ducking",       # sounds.list ducking, sound.micFirst answers on, sound.ducking event {on}
    "chat.batch",          # away from home (Control From Anywhere): chat events come together in chat.batch
    "chat.parts",          # chat.received parts (words and emote pictures), badgeInfo, first
    "chat.moderate",       # chat.delete, chat.timeout, chat.ban
    "chat.pin",            # chat.pin, chat.unpin; events chat.pinned, chat.unpinned (Pinned message plugin)
    "source.standBy",      # source.standBy: the Stand By card on / off; phone.update paused shows it too
    "chat.status",         # chat.status and its event: each chat connected, connecting, failed or off
    "chat.checkNow",       # chat.checkNow: chats waiting for a stream to start look again now (phone Go Live)
    "sound.type",          # sound.type {sound, type}; sounds.list type, soundTypes (Browser is Web Pages)
    "clips.length",        # clips.set seconds (5-600) and tracks; clips.status tracks, trackNames
    "automod.bans",        # automod.bans, automod.unban, automod.addDefaults
    "chat.polls",          # poll.start/end/status, prediction.start/settle; events poll.changed, prediction.changed (group "chat")
    "twitch.pins",         # twitch.pin, twitch.unpin, chat.announce
    "points.shop",         # shop.get, shop.set, shop.answer: the Points Shop (Viewer Requests grown)
    "blocked.sync",        # blockedWords.sync: Auto Mod's Blocked Words <-> Twitch's blocked terms
    "twitch.moderation",   # moderation.needs/held/unban/suspicious/warn/channels; event moderation.needs (group "chat")
    "chatbot.phone",       # chatbot.list, chatbot.run, chatbot.timers, chatbot.games; event chatbot.changed (group "chat")
    "chat.modes",          # chat.modes.get / chat.modes.set / chat.clear; event chat.modes.changed (group "chat")
    "audio.split",         # audioSplit.get/set/toggle/setChannel/addApp/removeApp
    "leaf.record",         # leafRecord.list, leafRecord.set, leafRecord.sendSound
    "build.quick",         # bloom.quickLayout, bloom.startFromCanvas, sprig.addToBlooms, sprig.copyForBloom, item.swap
    "chatbot.saps",        # chatbot.saps, chatbot.sap
    "chatbot.extras",      # chatbot.stats, chatbot.try, chatbot.raffle
    "points",              # points.get, points.top, points.give, points.games, points.bigWins
    "chatbot.draws",       # giveaway.get/open/close/draw/end, bet.get/open/lock/settle/cancel (Chat Bot Points)
    "chatbot.quotes",      # chatbot.quotes {search?, offset?, limit?, add?, number?, text?, game?, delete?}
    "sprouts",             # sprouts.list, sprouts.run, sprouts.stop; event sprouts.changed
    "chatbot.unfollows",   # chatbot.unfollows {track?, checkNow?, forget?}; event chatbot.unfollows.changed (Twitch)
    "looks.timed",         # look.flash, look.shake, look.blur, look.tint, look.stop: built in, off by themselves
    "bloom.rename",        # bloom.rename (twins and its own sprig follow), sprig.rename
    "details.edit",        # details.get, details.set, details.categories: title, category, tags (Stream Details)
    "details.youtubePrivacy",  # details.get youtubePrivacy: what the waiting YouTube stream really has
    "place.enhanced",      # place.set enhanced, enhancedMaxKbps, enhancedMaxTracks (Twitch Enhanced Broadcasting)
    "phone.streamKeys",    # phone.streamKeys: a paired phone gets the saved stream keys after Send on the PC
    "phone.log",           # phone.log: the companion app's log lines kept with the PC's (reports, log sharing)
    "sound.musicMode",     # sound.musicMode {sound, on}; sounds.list musicMode
    "item.transition",     # item.transition {item, onShow, onHide}: a leaf's Show / Hide transitions
    "phone.cameras",       # phone.cameras, phone.cameraKey: the companion app sends its camera without a 2nd pairing
    "phone.link",          # phone.cameras: code, fingerprint, pcId, streamCaps; event group "phone" by name:
                           # phone.keyframe, phone.health; mDNS _sprigcast._tcp (phone-link-protocol.md)
    "phone.usb",           # phone.cameras usb: a phone plugged in by cable reaches the page and API on 127.0.0.1
    "phone.update",        # phone.update: the app's battery, shown on the Phone leaf; phone.cameras battery
    "phone.tally",         # phone.cameras onAir; event phone.tally {code, onAir} (group "phone"): the On Air dot
    "phone.thumb",         # phone.thumb {code, maxSide}: a small JPEG of the leaf for the app's leaf cards
    "phone.addLeaf",       # phone.addLeaf {kind}: a paired phone makes its own Phone Camera or Phone Screen leaf
    "phone.away",          # phone.away {code, on}: Camera From Anywhere through the guest link; phone.cameras away
    "stream.marker",       # stream.marker {label}: Twitch stream marker and/or recording chapter; answers where
    "events.chat",         # group "chat" by name: chat.received, chat.deleted, chat.cleared; chat.recent; /phone page
    "actions.chat",        # chat.send: say something on Twitch, YouTube, Kick or all, as you or the Chat bot
    "actions.rewards",     # rewards.list, reward.pause/resume/toggle (SprigCast-made rewards); rewardId
    "filters.shape",       # filter.* and filters.list take shape (both, horizontal, vertical) for a sprig's placements
    "events.alert",        # event groups "alert" (follows, subs, cheers, raids, redemptions) and "chat" (by name)
    "chat.send.tiktok",    # chat.send platform tiktok (through TikFinity, Tools → Chat → TikFinity → Send TikTok Chat), in "all"
)


def features() -> list[str]:
    """FEATURES. (browser.h264, Web pages playing H.264/AAC themselves, isn't one: standard CEF has no H.264, so MP4
    files are converted to WebM for pages, but a streaming player such as Twitch's embed can't play.)"""
    return list(FEATURES)


# What {"steps": [...], "one_step": true} and "dry_run": true may hold: changes to the garden only, so all of them
# can be taken back together.
BATCH_ACTIONS = frozenset({
    "item.add", "item.place", "item.order", "item.show", "item.hide", "item.toggle", "item.lock", "item.remove",
    "item.duplicate", "item.toggleLock", "sound.toggle", "source.new", "source.set", "source.rename", "source.rotate", "source.remove", "sprig.remove",
    "filter.add", "filter.set", "filter.remove", "filter.move", "items.list", "layout.get",
    "sound.mute", "sound.volume", "sound.balance"})  # a sound's own settings: saved in the garden like the rest
PREVIEW = API_VERSION == 0
# The API versions an app can ask for with "api" in its first message. 0 (the default) is today's flat messages;
# 1 puts fields under "data", answers and events in camelCase, events as {event, group, data, at}, and needs the
# value for set actions (docs/api/conventions.md). 1 is a preview too until it's declared stable.
APIS = (0, 1)
# Older snake_case names in answers and events, spelled camelCase for API 1 apps (only these: a source's own
# settings keep their names, since source.set takes them as they are).
CAMEL_OUT = {"scale_x": "scaleX", "scale_y": "scaleY", "on_air": "onAir", "dry_run": "dryRun", "one_step": "oneStep",
             "same_on_both_canvases": "sameOnBothCanvases", "source_size": "sourceSize", "a_name": "aName",
             "a_in": "aIn", "b_name": "bName", "b_in": "bIn", "sources_removed": "sourcesRemoved",
             "unmatched_choices": "unmatchedChoices", "bandwidth_test": "bandwidthTest",
             "user_id": "userId", "reward_id": "rewardId", "skip_queue": "skipQueue"}
KEEP_INSIDE = frozenset({"settings", "data", "defaults"})  # keys whose contents are never renamed
# For API 1: a set action needs the value it sets (toggling is its own action, so a retried message can't flip it).
NEEDS_VALUE = {"sound.mute": ("muted", "sound.toggle"), "media.loop": ("on", "media.toggleLoop"),
               "item.lock": ("locked", "item.toggleLock"), "camera.set": ("on", "camera.toggle")}


def camel_out(value: Any) -> Any:
    """An answer or event for an API 1 app: CAMEL_OUT names renamed at every depth, except inside KEEP_INSIDE."""
    if isinstance(value, dict):
        return {CAMEL_OUT.get(k, k): (v if k in KEEP_INSIDE else camel_out(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [camel_out(v) for v in value]
    return value


def flat(message: Any) -> Any:
    """An API 1 message ({"id", "do", "data": {...}}, steps alike) as the flat message the actions read."""
    if not isinstance(message, dict):
        return message
    out = {k: v for k, v in message.items() if k != "data" or not isinstance(v, dict)}
    if isinstance(message.get("data"), dict) and ("do" in message or "steps" not in message):
        out.update({k: v for k, v in message["data"].items() if k not in ("do", "id", "steps")})
    if isinstance(out.get("steps"), list):
        out["steps"] = [flat(step) for step in out["steps"]]
    return out
EVENT_GROUPS = ("bloom", "item", "sprig", "sound", "filter", "source", "output", "transition", "media", "custom",
                "plugin", "garden", "path", "alert")
HIGH_VOLUME = ("meters", "chat", "phone")  # only when asked for by name: meters about 15 a second, chat a line each,
# phone (phone.keyframe, phone.health) only for the companion app
SOUND_KINDS = ("audio_input", "audio_output", "app_audio", "media")
MAX_STEPS = 100  # in one {"steps": [...]} list
MAX_WAIT_MS = 10 * 60 * 1000  # all its waits together


# A sound's monitor setting as the API says it (V1: Monitor Off / On / Only) and as the garden keeps it.
MONITOR_WORDS: dict[str, Any] = {"off": False, "on": True, "only": "only"}


def monitor_word(value: Any) -> str:
    return "only" if value == "only" else ("on" if value else "off")


class ApiError(Exception):
    is_answer = True  # what the app is told ("No sprig called ..."), not a fault: workers.run logs one INFO line

    def __init__(self, code: str, message: str, **extra: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra  # more for the app, e.g. doctor_warnings' list of warnings


class Later:
    """An answer that needs slow work first (a screenshot): job() runs on a worker thread, then then(future) on the
    window's thread turns its outcome into the answer (future.result() raises what the job raised).

    Only a connected app's single message is answered this way (NativeSession.receive): the window's thread never
    waits for the picture. Waiting there for it, events still handled (workers.wait_answering), left the window not
    answering for 514 ms on the PC (2026-11-20, build 44792233314)."""

    def __init__(self, job: Callable[[], Any], then: Callable[[Any], Any]):
        self.job, self.then = job, then

    def map(self, after: Callable[[Any], Any]) -> Later:
        first = self.then
        return Later(self.job, lambda future: after(first(future)))


def _saving(later: Later) -> Later:
    """A screenshot's Later whose file couldn't be written answers "failed", as the direct call does."""
    first = later.then

    def then(future):
        try:
            return first(future)
        except OSError as exc:
            raise ApiError("failed", f"Couldn't save the screenshot: {exc}") from exc

    return Later(later.job, then)


# What a bad_request message says about its field, so an app can act on it without reading English:
# "volume is missing." -> field "volume", reason "missing". Messages that name no field get neither.
_BAD_FIELD = (
    (re.compile(r"^([a-zA-Z_]+) is missing"), "missing"),
    (re.compile(r"^([a-zA-Z_]+) is empty"), "empty"),
    (re.compile(r"^([a-zA-Z_]+) (?:must be a number|must be a list|must be an? |has the wrong type|must be true or false)"),
     "wrong_type"),
    (re.compile(r"^([a-zA-Z_]+) must be (?:between )?-?[0-9.]+ (?:to|and) -?[0-9.]+"), "out_of_range"),
    (re.compile(r"^([a-zA-Z_]+) must be (?:one of )?[a-z_]+(?:, [a-z_]+)+,? (?:or [a-z_]+)?"), "not_one_of"),
)


def _bad(message: str, **extra: Any) -> ApiError:
    """bad_request; field and reason are added from the message when it names its field (see _BAD_FIELD)."""
    if "field" not in extra:
        for pattern, reason in _BAD_FIELD:
            found = pattern.match(message)
            if found:
                extra = {"field": found.group(1), "reason": reason, **extra}
                break
    return ApiError("bad_request", message, **extra)


def _vod_safe(source: Any) -> bool:
    """In the VOD-safe mix (places set to VOD-safe sound hear it); music is out unless set in."""
    from sprigcast.audio.mixer import is_music

    return bool(source.settings.get("vod", not is_music(source)))


def _monotonic() -> float:
    import time

    return time.monotonic()


def _close_card(card: Any) -> None:
    """Close a pop-up an answer no longer needs (it may be gone already)."""
    if card is None:
        return
    try:
        card.reject()
    except RuntimeError:  # its window went first
        pass


def _missing(message: str, what: str = "", name: Any = None) -> ApiError:
    """not_found, saying what kind of thing (bloom, sprig, source, item, filter, shape, state, place, hotkey,
    kind) and the name asked for, so an app can say exactly what's missing."""
    extra = {"what": what, "name": name} if what else {}
    return ApiError("not_found", message, **extra)


@dataclass
class Action:
    name: str
    fields: dict[str, str]  # field -> short description ("?" first = optional)
    about: str
    run: Callable[[dict[str, Any]], Any]
    module: str = ""  # the plugin that added it


def action(name: str, about: str, /, **fields: str):
    """Mark a NativeApi method as an action (fields: name -> description; start with ? when optional)."""

    def wrap(fn):
        fn._action = (name, about, fields)
        return fn

    return wrap


# New spellings of older action names, following the naming rule (docs/api/conventions.md). Both always work.
ACTION_ALIASES = {"record.togglePause": "record.toggle_pause", "filter.share": "filters.share",
                  # (user 2026-12-27 "add a group system") Build calls a sprig with several things a group: the
                  # group.* names act on sprigs, with a "group" (or groupId) field in place of "sprig" (sprigId)
                  "group.addToBlooms": "sprig.addToBlooms", "group.copyForBloom": "sprig.copyForBloom",
                  "group.remove": "sprig.remove", "group.state": "sprig.state", "group.rename": "sprig.rename",
                  "groups.list": "sprigs.list",
                  # camelCase spellings of plugin actions registered with an underscore (build 7)
                  "voiceChanger.get": "voice_changer.get", "voiceChanger.switch": "voice_changer.switch",
                  "doodles.takeDown": "doodles.take_down"}
GROUP_FIELDS = {"group": "sprig", "groupId": "sprigId"}  # in a group.* action named after a sprig.* one


def _group_fields(name: str, data: dict[str, Any]) -> dict[str, Any]:
    """A group.* alias's data with "group"/"groupId" spelled as the sprig.* action's "sprig"/"sprigId"."""
    if not name.startswith(("group.", "groups.")) or ACTION_ALIASES.get(name, name) == name:
        return data
    out = dict(data)
    for key, base in GROUP_FIELDS.items():
        if key in out:
            if out.get(base) is not None and out[base] != out[key]:
                raise _bad(f"{key} and {base} name different things: give one.", field=key, reason="conflict")
            out[base] = out.pop(key)
    return out

# {"bloomId": ...} names exactly one thing by its id (never by a name); {"bloom": ...} takes a name or an id.
ID_FIELDS = {"bloomId": "bloom", "sprigId": "sprig", "sourceId": "source", "itemId": "item", "soundId": "sound",
             "mediaId": "media", "filterId": "filter", "placeId": "place", "rewardId": "reward", "groupId": "group"}
EXACT = "_exact"  # in an action's data: the fields that came as an *Id, so their lookups take only ids


def _exact(data: dict[str, Any], key: str) -> bool:
    return key in data.get(EXACT, ())


def _snake(name: str) -> str:
    """scaleX -> scale_x, dryRun -> dry_run, boundsAlign -> bounds_align."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def aliased(fields: dict[str, str] | None, data: dict[str, Any], exact: bool = True) -> dict[str, Any]:
    """An action's data with its camelCase spellings (scaleX) turned into the snake_case fields it declares
    (scale_x), and *Id fields (bloomId) turned into their field (bloom), marked exact. A spelling the action
    declares itself is never changed, and a field given both ways keeps the declared one. exact=False (a plugin's
    action, which looks things up itself): *Id fields are only renamed."""
    declared = fields or {}
    out = dict(data)
    for key in list(out):
        if key in declared or not isinstance(key, str):
            continue
        base = ID_FIELDS.get(key)
        if base is not None:
            if base not in declared:
                continue  # not a field of this action: left alone
            if out.get(base) is not None and out[base] != out[key]:
                raise _bad(f"{key} and {base} name different things: give one.", field=key, reason="conflict")
            out[base] = out.pop(key)
            if exact:
                out[EXACT] = {*out.get(EXACT, ()), base}
            continue
        snake = _snake(key)
        if snake != key and snake in declared:
            value = out.pop(key)
            out.setdefault(snake, value)
    return out


NAME_MAX = 200  # a bloom, sprig, source, garden or path name: longer ones only ever came from a mistake


def _get(data: dict[str, Any], key: str, kind: type | tuple[type, ...], optional: bool = False, default: Any = None):
    """data[key] checked against kind (float accepts whole numbers; bools are never numbers)."""
    if data.get(key) is None:
        if optional:
            return default
        raise _bad(f"{key} is missing.")
    value = data[key]
    if kind in (float, (int, float), int):
        if isinstance(value, bool) or not isinstance(value, int if kind is int else (int, float)):
            raise _bad(f"{key} must be a number.")
        return value if kind is int else float(value)
    if not isinstance(value, kind):
        raise _bad(f"{key} has the wrong type.")
    if key == "name" and isinstance(value, str) and len(value) > NAME_MAX:
        raise _bad(f"name is too long ({NAME_MAX} characters at most).")
    return value


def _check_filter_settings(kind, settings: dict[str, Any]) -> None:
    """A filter's settings as an app sent them: each known one must be the right type and in its range (a list
    for a number was saved and ended the drawing thread at every start, sim PC 2026-11-28)."""
    from sprigcast.core.filters import setting_problem

    fields = {f.key: f for f in kind.fields}
    for key, value in settings.items():
        problem = setting_problem(fields[key], value) if key in fields else ""
        if problem:
            raise _bad(f"{kind.kind}'s {key} {problem}.")


def _type_problem(usual: Any, value: Any) -> str:
    """Why `value` can't stand where a source kind's usual value is `usual`, or "" when it can."""
    import math

    if isinstance(usual, bool):
        return "" if isinstance(value, bool) else "must be true or false"
    if isinstance(usual, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return "must be a number"
        return ""
    if isinstance(usual, str):
        return "" if isinstance(value, str) else "must be text"
    return ""


# Settings any leaf may carry whatever its kind (its sound in the Sound card, its look, Live states...), so they're
# never named as unknown: a media's "muted" is real though media's defaults don't list it (Dew, build 13).
SHARED_SETTINGS = frozenset((
    "monitor_db", "monitor_low_delay", "duck_voice", "muted_talk_off", "in_split", "split_made", "split_held",
    "music_mode", "apps_own", "capture_of", "hide", "stand_by_style", "stand_by_line", "leaf_record", "look",
    "custom_look", "keep_running", "follows", "sound_id"))


def _unknown_settings(kind: str, sent: dict[str, Any]) -> list[str]:
    """Settings an app sent that the kind doesn't have (kept, but nothing reads them), so the answer can say so.
    Only for kinds that list their settings and check none themselves (a plugin's check_settings may take more)."""
    from sprigcast.core.source import source_class

    cls = source_class(kind)
    defaults = getattr(cls, "defaults", None) or {}
    if not defaults or getattr(cls, "check_settings", None) is not None:
        return []
    from sprigcast.control.who import SOUND_KEYS

    known = set(defaults) | set(SOUND_KEYS) | SHARED_SETTINGS | ({"sound"} if kind == "browser" else set()) | ({"file"} if "path" in defaults else set())
    return sorted(k for k in sent if k not in known)


def _checked_settings(col, kind: str, settings: dict[str, Any]) -> dict[str, Any]:
    """Settings an app sends, checked by the source's kind when it can (a plugin's check_settings(col, settings)
    returns them tidied, e.g. a name matched to an id, or raises ValueError saying what's wrong)."""
    from sprigcast.core.source import source_class

    cls = source_class(kind)
    if kind == "browser" and "sound" in settings:  # the web page card's Sound pick, as one setting (2026-12-16)
        settings = dict(settings)
        sound = settings.pop("sound")
        if sound not in ("sprigcast", "speakers", "off"):
            raise _bad("browser's sound must be sprigcast, speakers or off.", field="sound")
        settings["mute"] = sound == "off"
        if sound != "off":
            settings["audio_to_mixer"] = sound == "sprigcast"
    defaults = getattr(cls, "defaults", None) or {}
    if "path" in defaults and "file" not in defaults and "file" in settings and "path" not in settings:
        # A media leaf's file is its path: "file" was taken and dropped, so the leaf played nothing (Dew, build 12)
        settings = dict(settings)
        settings["path"] = settings.pop("file")
    for key, usual in defaults.items():
        # A value of another type than the kind's own (a list for a number, nothing for text) made the source
        # fail every time it was drawn (sim PC 2026-11-28).
        if key in settings and (problem := _type_problem(usual, settings[key])):
            raise _bad(f"{kind}'s {key} {problem}.")
    check = getattr(cls, "check_settings", None)
    if check is None:
        return settings
    try:
        return dict(check(col, dict(settings)))
    except ValueError as exc:
        raise _bad(str(exc)) from None


_PLUGIN_ACTIONS: dict[str, Action] = {}
ALWAYS_SENT = "app.closing"  # sent just before SprigCast closes (or its server stops): look again soon
_PLUGIN_EVENTS: set[str] = set()  # the first word of events plugins send ("snap" for snap.taken): group "plugin"
_PLUGIN_EVENT_NAMES: set[str] = set()  # the whole names, for a plugin event whose first word is SprigCast's own
_PLUGIN_EVENT_GROUPS: dict[str, str] = {}  # a plugin event sent to a group other than "plugin" ("channel.followed": "alert")
PLUGIN_GROUPS = ("plugin", "alert", "chat")  # the groups a plugin may send to


def _camel(row: dict[str, Any]) -> dict[str, Any]:
    """{"user_id": ...} -> {"userId": ...}, one level."""
    return {re.sub(r"_([a-z])", lambda m: m.group(1).upper(), k): v for k, v in row.items()}


def send_event(api, name: str, data: dict[str, Any], group: str = "plugin") -> None:
    """For plugins: tell connected apps something happened, e.g. send_event(api, "snap.taken", {...}).

    Apps get it in the "plugin" event group as {"event": name, ...data}. A platform happening (a follow, a sub,
    a raid, a redemption) goes to group="alert" instead, and a chat line to group="chat" (only for apps that ask
    for it by name). Call it on the UI thread (an action, hotkey or right-click entry is).
    """
    if "." not in name:
        raise ValueError("plugin events are named '<plugin>.<what>'")
    if group not in PLUGIN_GROUPS:
        raise ValueError(f"plugin events go to one of {', '.join(PLUGIN_GROUPS)}")
    if group == "plugin":
        _PLUGIN_EVENTS.add(name.split(".", 1)[0])
        _PLUGIN_EVENT_NAMES.add(name)
    else:
        _PLUGIN_EVENT_GROUPS[name] = group
    api.plugin_event(name, data)


def register_action(name: str, about: str, fields: dict[str, str], run: Callable[[Any, dict[str, Any]], Any]) -> None:
    """For plugins: add an action to the SprigCast API. Name it "<plugin>.<thing>".

    run(api, data) gets the NativeApi (api.col is the scene collection, api.host.commit("items")
    saves and redraws after a change) and the fields the app sent; raise ApiError to fail.
    """
    if "." not in name:
        raise ValueError("name plugin actions <plugin>.<thing>")
    import sys

    module = sys._getframe(1).f_globals.get("__name__", "")
    _PLUGIN_ACTIONS[name] = Action(name, dict(fields), about, run, module)


_STORE_ACTIONS: dict[str, str] | None = None


def _store_action_plugins() -> dict[str, str]:
    """Action name -> the store plugin that brings it ("roll.spin" -> "Barrel Roll"), read from the store's files
    without running them, so an app asking for one that isn't added hears which plugin to add.

    An installed SprigCast has the list in its code pack, made at build: reading every store plugin's file here held
    the window 354 ms when an app's first request came in at start (Dew, build 15 on the PC, 2026-12-31)."""
    global _STORE_ACTIONS
    if _STORE_ACTIONS is None:
        from sprigcast import codepack
        from sprigcast.plugin_store import STORE_DIR, actions_in, catalog

        pack = codepack.current()
        packed = pack.actions if pack is not None else None
        found: dict[str, str] = {}
        for plugin in catalog():
            if packed is not None and plugin.file.parent == STORE_DIR:
                names = packed.get(plugin.file.name, ())
            else:
                try:
                    names = actions_in(plugin.file.read_text(encoding="utf-8"))
                except OSError:
                    continue
            for name in names:
                found[name] = plugin.name
        _STORE_ACTIONS = found
    return _STORE_ACTIONS


def unregister_actions(module: str) -> list[str]:
    """Forget the actions a plugin module added (when it's removed)."""
    gone = [n for n, a in _PLUGIN_ACTIONS.items() if module and a.module == module]
    for name in gone:
        del _PLUGIN_ACTIONS[name]
    return gone


def _away_state(code: str) -> dict[str, Any]:
    """phone.cameras away: Camera From Anywhere's switch, room and state (off when the module isn't loaded)."""
    import sys

    module = sys.modules.get("sprigcast.app.phone_away")
    if module is None or module._away is None:
        return {"on": False, "room": "", "state": "off"}
    return module._away.state(code)


def _battery(session) -> dict | None:
    """phone.cameras' battery: what the app last said (phone.update), or None."""
    battery = getattr(session, "battery", None) if session is not None else None
    return {"pct": battery[0], "charging": battery[1]} if battery else None


class NativeApi:
    def __init__(self, host):
        self.host = host
        self.actions: dict[str, Action] = {}
        for attr in dir(self):
            if isinstance(getattr(type(self), attr, None), property):
                continue  # (col and friends need the window, which may not be there yet: open_early)
            fn = getattr(self, attr)
            meta = getattr(fn, "_action", None)
            if meta:
                name, about, fields = meta
                self.actions[name] = Action(name, fields, about, fn)
        self._last: dict[str, Any] | None = None
        self.custom_event: Callable[[dict[str, Any]], None] = lambda data: None
        self.plugin_event: Callable[[str, dict[str, Any]], None] = lambda name, data: None  # set by the server
        self.last_clip: list[str] = []
        self.later_ok = False  # set while a connected app's single message is answered: slow work may come Later

    def _later(self, name: str):
        """The host's Later version of a slow call, when one may be used now; else None."""
        return getattr(self.host, name, None) if self.later_ok else None

    @property
    def col(self):
        return self.host.collection

    def all_actions(self) -> dict[str, Action]:
        """Built-in actions and plugin ones (plugins can arrive and leave while SprigCast runs)."""
        out = dict(self.actions)
        for name, extra in _PLUGIN_ACTIONS.items():
            if name not in out:
                out[name] = Action(name, extra.fields, extra.about, lambda data, run=extra.run: run(self, data))
        return out

    def run(self, name: str, data: dict[str, Any]) -> Any:
        data = _group_fields(name, data)
        name = ACTION_ALIASES.get(name, name)
        found = self.actions.get(name)
        if found is None and name in _PLUGIN_ACTIONS:
            # (user 2026-12-25) a plugin's action in the log: which one ran and, on a crash, why (not its data)
            if not name.endswith((".get", ".list", ".state", ".status")):  # reads (apps ask often) stay out
                log.info(f"plugin action {name}")  # its own message: one busy action never holds back another
            try:
                return _PLUGIN_ACTIONS[name].run(self, data)
            except ApiError as exc:
                log.info("plugin action %s: %s", name, exc)
                raise
            except Exception:
                log.exception("plugin action %s failed", name)
                raise
        if found is None:
            plugin = _store_action_plugins().get(name)
            if plugin is not None:  # a store plugin's action, but that plugin isn't added
                raise ApiError("plugin_missing", f"Add the {plugin} plugin in SprigCast (Tools › Plugins › Store).")
            raise ApiError("unknown_action", f"No action {name!r}. app.actions lists them all.")
        return found.run(data)

    # Lookups ---------------------------------------------------------------------------

    @action("bloom.new", "Make an empty bloom (with its own sprig, where what you add goes).", name="name",
            shape="?both (default: every canvas), horizontal or vertical")
    def bloom_new(self, data):
        name = _get(data, "name", str).strip()
        if not name:
            raise _bad("name is empty.")
        if any(s.kind == "show" and s.name == name for s in self.col.scenes):
            raise ApiError("busy", f"There's already a bloom called {name!r}.", field="name", reason="already_exists")
        shape = self._shape(data)
        canvases = [c.id for c in self.col.canvases if c.enabled or c.id == self.col.canvases[0].id]
        canvases = canvases if shape == "both" else [shape]
        bloom = self.col.new_bloom(name, canvases)
        self.host.commit("scenes")
        return self._bloom_info(bloom)

    @action("bloom.remove", "Remove a bloom (in every shape). A sprig no other bloom holds goes with it, unless it's "
            "filed in a folder, has Live states or is named elsewhere; sprigsRemoved names those that went. Sources stay "
            "while other blooms use them.", bloom="name or id")
    def bloom_remove(self, data):
        bloom = self._bloom(data)
        if all(len(self.col.scenes_for(s.canvas)) <= 1 for s in self.col.linked_with(bloom.id)):
            raise ApiError("not_allowed", "Each canvas needs at least one bloom.")
        gone = self.col.remove_bloom(bloom)
        self.host.commit("scenes")
        log.info("control: bloom.remove took %d sprig(s) no other bloom held with it", len(gone))
        return {"removed": bloom.name, "sprigsRemoved": gone}

    def _shapes(self) -> list[str]:
        return [c.id for c in self.col.canvases]

    def _shape(self, data: dict[str, Any]) -> str:
        shape = _get(data, "shape", str, optional=True, default="both")
        if shape != "both" and shape not in self._shapes():
            raise _bad(f"shape must be both or one of {', '.join(self._shapes())}.")
        return shape

    def _bloom(self, data: dict[str, Any], key: str = "bloom") -> Scene:
        """A bloom by id or name (any shape's name); returns the main one (the first canvas's when linked)."""
        wanted = _get(data, key, str)
        shows = [s for s in self.col.scenes if s.kind == "show"]
        scene = next((s for s in shows if s.id == wanted), None) or (
            None if _exact(data, key) else next((s for s in shows if s.name == wanted), None))
        if scene is None:
            if any(s.kind == "part" and (s.id == wanted or s.name == wanted) for s in self.col.scenes):
                raise ApiError("not_allowed", f"{wanted!r} is a sprig: sprigs show inside blooms.")
            raise _missing(f"No bloom called {wanted!r}.", "bloom", wanted)
        return self._main_shape(scene)

    def _main_shape(self, scene: Scene, families: dict[str, list[Scene]] | None = None) -> Scene:
        family = families[scene.id] if families is not None and scene.id in families else self.col.linked_with(scene.id)
        order = {cid: i for i, cid in enumerate(self._shapes())}
        return min(family, key=lambda s: order.get(s.canvas, 99))

    def _families(self) -> dict[str, list[Scene]]:
        """Every scene's linked_with, worked out in one pass. Asked scene by scene (each a walk of every scene,
        twice), the API's look at what changed held the window 409 ms on the PC with a big garden while an app
        was connected (2026-11-18 pop-up sweep)."""
        scenes = self.col.scenes
        index = {id(s): i for i, s in enumerate(scenes)}
        by_id: dict[str, Scene] = {}
        for s in scenes:
            by_id.setdefault(s.id, s)  # scene() finds the first of an id
        partners: dict[str, list[Scene]] = {s.id: [] for s in scenes}
        for o in scenes:
            target = by_id.get(o.linked_to) if o.linked_to else None
            if target is None or target is o or o.canvas == target.canvas:
                continue
            if o.kind == "show":
                partners[target.id].append(o)  # in linked_with(target): o.linked_to == scene.id
            if target.kind == "show":
                partners[o.id].append(target)  # in linked_with(o): scene.linked_to == target.id
        out = {}
        for sid, scene in by_id.items():
            seen, others = set(), []
            for o in sorted(partners[sid], key=lambda x: index[id(x)]):
                if id(o) not in seen and o is not scene:
                    seen.add(id(o))
                    others.append(o)
            out[sid] = [scene] + others
        return out

    def _in_shape(self, bloom: Scene, shape: str) -> list[Scene]:
        family = self.col.linked_with(bloom.id)
        if shape == "both":
            return family
        found = [s for s in family if s.canvas == shape]
        if not found:
            raise _missing(f"{bloom.name!r} has no {shape} shape.", "shape", shape)
        return found

    def _sprig(self, data: dict[str, Any], key: str = "sprig") -> Scene:
        wanted = _get(data, key, str)
        parts = self.col.parts()
        part = next((p for p in parts if p.id == wanted), None) or (
            None if _exact(data, key) else next((p for p in parts if p.name == wanted), None))
        if part is None and wanted:  # a linked vertical sprig's id: the sprig it's a layout of (filters are shared)
            layouts = [s for s in self.col.scenes if s.kind == "part" and s.shape_of]
            layout = next((s for s in layouts if s.id == wanted), None) or (  # or its name, before linking or now
                None if _exact(data, key) else next((s for s in layouts if wanted in (s.name, s.own_name)), None))
            part = next((p for p in parts if layout is not None and p.id == layout.shape_of), None)
        if part is None:
            raise _missing(f"No sprig called {wanted!r}.", "sprig", wanted)
        return part

    def _holder(self, data: dict[str, Any]) -> tuple[Scene, list[Scene]]:
        """The bloom or sprig named by "bloom" or "sprig", and its layouts in the asked shape(s)."""
        shape = self._shape(data)
        if data.get("sprig") is not None:
            part = self._sprig(data)
            shapes = self.col.shapes(part)
            if shape != "both":
                shapes = [self.col.shape_for(part, shape)]
            return part, shapes
        bloom = self._bloom(data)
        return bloom, self._in_shape(bloom, shape)

    def _source(self, data: dict[str, Any], key: str) -> SourceConfig:
        wanted = _get(data, key, str)
        sources = [s for s in self.col.sources if s.kind != PART_KIND]
        source = next((s for s in sources if s.id == wanted), None) or (
            None if _exact(data, key) else self._by_name(sources, wanted))
        if source is None:
            source = self.col.source_by_id(wanted)  # its id as it was spelled before, or is now
            if source is not None and source.kind == PART_KIND:
                source = None
        if source is None:
            raise _missing(f"No source called {wanted!r}.", "source", wanted)
        return source

    def _by_name(self, sources: list[SourceConfig], wanted: str) -> SourceConfig | None:
        """The source with this name. Two can share one once a sprig taken out of its last bloom lets its name go
        (Bramble 01-02, PR 3260): the one placed somewhere is meant, not the leftover in no bloom."""
        named = [s for s in sources if s.name == wanted]
        if len(named) < 2:
            return named[0] if named else None
        left = self.col.sources_left_out()  # placed only in sprigs no bloom holds (and their sounds)
        placed = {item.source for scene in self.col.scenes for item in scene.items}
        shown = {s.id for s in named if s.id in placed and s.id not in left}
        chosen = next((s for s in named if s.id in shown), named[0])
        log.info("control: %d sources share a name; the one %s was taken", len(named),
                 "a bloom shows" if chosen.id in shown else "listed first (no bloom shows any)")
        return chosen

    @staticmethod
    def _has_sound(source: SourceConfig) -> bool:
        if source.kind in SOUND_KINDS:
            return True
        if source.kind == "browser":
            from sprigcast.sources.browser import sound_to_mixer

            return sound_to_mixer(source.settings)
        if source.kind == "android_screen":
            from sprigcast.sources.android_screen import sound_on

            return sound_on(source.settings)
        from sprigcast.audio.split import plugin_heard  # a plugin with a sound of its own, as control/api.py and the
        # Sound page count it (Alder, build 12)

        return plugin_heard(source)

    def _sound(self, data: dict[str, Any]) -> SourceConfig:
        source = self._source(data, "sound")
        if not self._has_sound(source):
            raise ApiError("not_allowed", f"{source.name!r} has no sound.")
        return source

    def _item_name(self, source_id: str) -> str:
        source = next((s for s in self.col.sources if s.id == source_id), None)
        if source is None:
            return source_id
        part = self.col.part_of(source)
        return part.name if part is not None else source.name

    def _item_key(self, source_id: str) -> str:
        """An item's id: its source's id, or for a placed sprig the sprig's id (the same in every shape)."""
        source = next((s for s in self.col.sources if s.id == source_id), None)
        part = self.col.part_of(source) if source is not None else None
        return part.id if part is not None else source_id

    def _matching_items(self, layouts: list[Scene], wanted: str, exact: bool = False) -> list[SceneItem]:
        """Items whose id, source id or name is wanted (exact: only an id, as itemId asks)."""
        out = []
        for layout in layouts:
            for item in layout.items:
                names = (self._item_key(item.source), item.source) if exact else \
                    (self._item_key(item.source), item.source, self._item_name(item.source))
                if wanted in names:
                    out.append(item)
        if not out:
            alias = self.col.source_by_id(wanted)  # its id as it was spelled before, or is now
            if alias is not None and alias.id != wanted:
                return self._matching_items(layouts, alias.id, exact)
        return out

    def _items(self, data: dict[str, Any]) -> tuple[Scene, list[SceneItem]]:
        """The holder and the items named by "item", in every asked shape. Blooms hold sprigs only, so an item
        that isn't in a bloom shape itself is looked for in that shape's own sprig: {"bloom": "Chatting", "item":
        "Cam"} finds the Cam. Each shape is looked at on its own, so an item that sits in the bloom itself in one
        shape and in its sprig in the other is still found in both."""
        holder, layouts = self._holder(data)
        wanted = _get(data, "item", str)
        items: list[SceneItem] = []
        for layout in layouts:
            exact = _exact(data, "item")
            found = self._matching_items([layout], wanted, exact)
            if not found and data.get("sprig") is None:
                sprig = self.col.bloom_sprig(layout)
                if sprig is not None:
                    found = self._matching_items([self.col.shape_for(sprig, layout.canvas)], wanted, exact)
            items += [item for item in found if all(item is not seen for seen in items)]
        if not items:
            raise _missing(f"{holder.name!r} has no item {wanted!r}.", "item", wanted)
        return holder, items

    def _filter(self, source: SourceConfig, data: dict[str, Any]) -> Filter:
        wanted = _get(data, "filter", str)
        found = next((f for f in source.filters if f.id == wanted), None)
        if found is None and _exact(data, "filter"):
            raise _missing(f"{source.name!r} has no filter with the id {wanted!r}.", "filter", wanted)
        found = found or next((f for f in source.filters if f.name == wanted), None) \
            or next((f for f in source.filters if f.kind == wanted), None)
        if found is None:  # a filter's name today or before the one-word names ("Greenscreen" or "Chroma Key")
            from sprigcast.core.filters import kind_for_label

            kind = kind_for_label(wanted)
            found = next((f for f in source.filters if kind and f.kind == kind), None)
        if found is None:
            raise _missing(f"{source.name!r} has no filter {wanted!r}.", "filter", wanted)
        return found

    # Describing -------------------------------------------------------------------------

    def _bloom_info(self, bloom: Scene) -> dict[str, Any]:
        family = self.col.linked_with(bloom.id)
        on_air = [s.canvas for s in family if self.col.active_scenes.get(s.canvas) == s.id]
        # "folder" stays for older readers: blooms are one list now (user 2026-12-28), so it is always null
        return {"id": bloom.id, "name": bloom.name, "shapes": {s.canvas: s.id for s in family},
                "onAir": on_air, "folder": None, "live": bloom.show_on_live}

    def _blooms(self, families: dict[str, list[Scene]] | None = None) -> list[Scene]:
        families = self._families() if families is None else families
        seen: set[str] = set()
        out = []
        for canvas_id in self._shapes():
            for scene in self.col.scenes_for(canvas_id):
                if scene.id in seen:
                    continue
                main = self._main_shape(scene, families)
                seen.update(s.id for s in families[scene.id])
                out.append(main)
        return out

    def _sound_info(self, source: SourceConfig) -> dict[str, Any]:
        st = source.settings
        return {"id": source.id, "name": source.name, "kind": source.kind, "muted": bool(st.get("muted", False)),
                "volumeDb": float(st.get("volume_db", 0.0)), "balance": float(st.get("balance", 0.0) or 0.0),
                "monitor": monitor_word(st.get("monitor")), "vodSafe": _vod_safe(source),
                "musicMode": bool(st.get("music_mode", False)), "type": self._sound_type(st.get("group"))}

    def _sound_types(self) -> list[dict[str, str]]:
        return [{"name": str(t.get("name", "")), "color": str(t.get("color", ""))}
                for t in self.col.audio.sound_types if t.get("name")]

    def _sound_type(self, group: Any) -> str:
        """A sound's type as the Sound card shows it: its own, else Other (or the last) when that type is gone."""
        names = [t["name"] for t in self._sound_types()]
        if group in names:
            return str(group)
        return "Other" if "Other" in names else (names[-1] if names else "")

    def _filter_info(self, f: Filter) -> dict[str, Any]:
        from sprigcast.core.filters import settings_for

        return {"id": f.id, "name": f.name, "kind": f.kind, "on": f.enabled, "settings": settings_for(f.kind, f.settings)}

    # App --------------------------------------------------------------------------------

    @action("app.info", "Version, API version, the shapes that are on, each canvas's size, event groups, features, "
            "and whether SprigCast itself is streaming or recording.")
    def app_info(self, data):
        return {"app": "SprigCast", "version": __version__, "build": build_label(), "api": API_VERSION, "preview": PREVIEW,
                "shapes": [c.id for c in self.col.canvases if c.enabled],
                "canvases": [{"id": c.id, "width": c.width, "height": c.height, "fps": c.fps, "enabled": c.enabled}
                             for c in self.col.canvases],
                "events": list(EVENT_GROUPS + HIGH_VOLUME), "features": features(),
                # SprigCast's own sending, never the channel being live from elsewhere (a phone, 2026-12-17)
                "streaming": self.host.stream_status() is not None, "recording": self.host.record_status() is not None}

    @action("app.protocol", "The whole API described for programs: every action with typed fields (type, needed, "
            "default, range, words it takes), every event, error code, error reason and close code.")
    def app_protocol(self, data):
        from sprigcast.control.spec import protocol

        return protocol()

    @action("app.actions", "Every action with what it does and its fields (fields starting with ? are optional).")
    def app_actions(self, data):
        return {"actions": [{"do": a.name, "about": a.about, "fields": a.fields}
                            for a in sorted(self.all_actions().values(), key=lambda a: a.name)]}

    @action("plugins.list", "The plugins that are added (enabled) and the store's others (not enabled), each with "
            "the actions it brings.")
    def plugins_list(self, data):
        import sys

        from sprigcast.plugin_store import catalog

        found: dict[str, dict[str, Any]] = {}
        for extra in sorted(_PLUGIN_ACTIONS.values(), key=lambda a: a.name):
            if extra.module.startswith("sprigcast_plugin_") and extra.module not in sys.modules:
                continue  # removed
            head = getattr(sys.modules.get(extra.module), "PLUGIN", None) or {}
            pid = head.get("id") or extra.module.removeprefix("sprigcast_plugin_") or extra.name.split(".", 1)[0]
            entry = found.setdefault(pid, {"id": pid, "plugin": pid, "name": head.get("name", pid),
                                           "version": head.get("version"), "enabled": True, "actions": []})
            entry["actions"].append(extra.name)
        store = _store_action_plugins()
        for plugin in catalog():
            if plugin.id not in found:
                # Added but bringing no actions (Live captions, a source): its module is loaded all the same
                added = f"sprigcast_plugin_{plugin.id}" in sys.modules
                found[plugin.id] = {"id": plugin.id, "plugin": plugin.id, "name": plugin.name, "version": plugin.version,
                                    "enabled": added, "actions": sorted(a for a, n in store.items() if n == plugin.name)}
        return {"plugins": sorted(found.values(), key=lambda p: (not p["enabled"], str(p["name"]).lower()))}

    @action("plugins.simulations", "The made-up Twitch, YouTube and Kick events a plugin leaf's right-click › Preview "
            "offers: {\"source\"} answers {\"simulations\": [{\"id\", \"label\", \"platform\"}]}.")
    def plugins_simulations(self, data):
        from sprigcast.core.source import source_class

        config = next((s for s in self.col.sources if s.id == str(data.get("source") or "")), None)
        if config is None:
            raise ApiError("not_found", "No leaf with that id.")
        cls = source_class(config.kind)
        made = cls.simulations({**getattr(cls, "defaults", {}), **config.settings}) if cls is not None else []
        return {"simulations": [{"id": i, "label": label, "platform": p} for i, label, p in made]}

    @action("plugins.simulate", "Show a made-up event on a plugin leaf, as right-click › Preview does: "
            "{\"source\", \"simulation\": \"twitch:follow\"}. Nothing is sent to a platform or chat and no "
            "count changes. A leaf no bloom on screen shows is refused (not_allowed, reason not_on_screen).")
    def plugins_simulate(self, data):
        source_id, simulation = str(data.get("source") or ""), str(data.get("simulation") or "")
        # (The host is the window's Control API view, with no engine of its own: asking it for one found nothing,
        # so every leaf "wasn't showing" (Dew, 0.6 test build 1). It hands out running sources by id.)
        instance = getattr(self.host, "source_instance", None)
        source = instance(source_id) if instance is not None else None
        if source is None:
            raise ApiError("not_found", "That leaf isn't showing now (put it on a bloom first).")
        if getattr(source, "asleep", False):  # running, but no bloom on screen shows it: nobody sees or hears it
            raise ApiError("not_allowed", f"{source_id} isn't on screen in any bloom, so nobody would see or hear "
                                          "the Preview: show a bloom it's in first.", reason="not_on_screen")
        from sprigcast.core import previews

        if not previews.play(source, simulation):
            # simulate() says False both for an id it doesn't have and for one it can't show now (Pond Cast while
            # another Preview shows, Random Clip Player off its bloom): told apart here (Dew, build 12)
            try:
                listed = {s["id"] for s in self.plugins_simulations({"source": source_id})["simulations"]}
            except ApiError:  # running but not in the garden's list (a test leaf): only "no such one" is left
                listed = set()
            if simulation in listed:
                raise ApiError("busy", f"{source_id} can't show {simulation!r} right now (another Preview may "
                                       "still be showing, or what it needs isn't on the bloom). Try again soon.")
            raise ApiError("bad_request", f"{source_id} has no simulation {simulation!r} (plugins.simulations "
                                          "lists them).", field="simulation")
        return {"shown": simulation}

    @action("app.stats", "Frames per second, render time and memory.")
    def app_stats(self, data):
        return self.host.stats()

    @action("app.optimize", "Open Optimize for this PC, as its button does: it checks the PC, then you pick what "
                            "to apply. Answers at once (opened, or note why not); optimize.finished says what was "
                            "applied when it closes. Not while live, recording or keeping clips.")
    def app_optimize(self, data):
        opener = getattr(self.host, "open_optimize", None)
        if opener is None:
            raise ApiError("not_allowed", "Optimize isn't in this SprigCast.")
        problem = opener()
        if problem:
            return {"opened": False, "note": problem}
        return {"opened": True}

    @action("app.checkUpdates", "Look for a newer SprigCast now, as Check for updates does. Answers available, "
                                "version (the newer one, else null) and current. When one is out SprigCast shows its "
                                "update pop-up too (while live or recording it waits until both are off).")
    def app_check_updates(self, data):
        later = self._later("check_updates_later")
        if later is None:
            if getattr(self.host, "check_updates_later", None) is None:
                raise ApiError("not_allowed", "This SprigCast can't check for updates.")
            raise ApiError("not_allowed", "app.checkUpdates can't be a step: send it on its own.")
        return later()

    @action("app.broadcast", "Send your own event to every connected app.", data="any object")
    def app_broadcast(self, data):
        self.custom_event(_get(data, "data", dict))

    @action("hotkey.run", "Do what a hotkey does (hotkey.list shows them). note says why when it couldn't.",
            hotkey="hotkey action id")
    def hotkey_run(self, data):
        wanted = _get(data, "hotkey", str)
        if wanted not in {a for a, _ in self.host.hotkeys()}:
            raise _missing(f"No hotkey action {wanted!r}.", "hotkey", wanted)
        note = self.host.trigger_hotkey(wanted)
        return {"hotkey": wanted, "note": note if isinstance(note, str) else None}

    @action("hotkey.list", "Hotkey actions and what they do.")
    def hotkey_list(self, data):
        return {"hotkeys": [{"id": a, "about": label} for a, label in self.host.hotkeys()]}

    # Gardens and paths -------------------------------------------------------------------
    # A garden is a whole set of blooms (OBS's scene collection); a path is where and how the show
    # goes out: places, encoder, recording (OBS's profile). See core/gardens.py.

    def _shelf(self) -> dict[str, Any]:
        lists = getattr(self.host, "shelf_lists", None)
        if lists is None:
            return {"garden": "Main", "gardens": ["Main"], "path": "Main", "paths": ["Main"]}
        return lists()

    def _shelf_do(self, kind: str, op: str, name: str, new_name: str = "") -> None:
        run = getattr(self.host, "shelf_do", None)
        if run is None:
            raise ApiError("not_allowed", "Not here.")
        problem = run(kind, op, name, new_name)
        if problem:
            code = "not_found" if problem.startswith("No ") else "busy" if problem.startswith("Stop ") else \
                "not_allowed"
            raise ApiError(code, problem)

    @action("gardens.list", "Every garden (a whole set of blooms) A-Z, and the one in use.")
    def gardens_list(self, data):
        shelf = self._shelf()
        return {"garden": shelf["garden"], "gardens": shelf["gardens"]}

    @action("garden.switch", "Switch to another garden.", garden="name")
    def garden_switch(self, data):
        self._shelf_do("garden", "switch", _get(data, "garden", str))
        return {"garden": self._shelf()["garden"]}

    @action("garden.new", "Make a garden and switch to it: empty, or a copy of one.", name="name for it",
            copy="?garden to copy")
    def garden_new(self, data):
        name, copy = _get(data, "name", str), _get(data, "copy", str, optional=True)
        if copy:
            self._shelf_do("garden", "duplicate", copy, name)
        else:
            self._shelf_do("garden", "new", name)
        self._shelf_do("garden", "switch", name)
        return {"garden": self._shelf()["garden"]}

    @action("paths.list", "Every path (where and how you go out: places, encoder, recording) A-Z, and the one in use.")
    def paths_list(self, data):
        shelf = self._shelf()
        return {"path": shelf["path"], "paths": shelf["paths"]}

    @action("path.switch", "Switch to another path (not while live or recording).", path="name")
    def path_switch(self, data):
        self._shelf_do("path", "switch", _get(data, "path", str))
        return {"path": self._shelf()["path"]}

    @action("path.new", "Make a path and switch to it: empty, or a copy of one.", name="name for it",
            copy="?path to copy")
    def path_new(self, data):
        name, copy = _get(data, "name", str), _get(data, "copy", str, optional=True)
        if copy:
            self._shelf_do("path", "duplicate", copy, name)
        else:
            self._shelf_do("path", "new", name)
        self._shelf_do("path", "switch", name)
        return {"path": self._shelf()["path"]}

    # Blooms -----------------------------------------------------------------------------

    @action("blooms.list", "Every bloom, its shapes and which shapes it's on air in.")
    def blooms_list(self, data):
        return {"blooms": [self._bloom_info(b) for b in self._blooms()],
                "onAir": {cid: sid for cid, sid in self.col.active_scenes.items()}}

    @action("bloom.show", "Put a bloom on air.", bloom="name or id", shape="?both (default), horizontal or vertical")
    def bloom_show(self, data):
        bloom = self._bloom(data)
        for scene in self._in_shape(bloom, self._shape(data)):
            self.col.active_scenes[scene.canvas] = scene.id
        self.host.commit("program")
        return self._bloom_info(bloom)

    @action("bloom.current", "The bloom on air in each shape.")
    def bloom_current(self, data):
        out = {}
        for cid in self._shapes():
            scene = self.col.active_scene(cid)
            out[cid] = None if scene is None else {"id": scene.id, "name": scene.name}
        return {"onAir": out}

    # Items and sprigs -------------------------------------------------------------------------

    @action("items.list", "What's inside a bloom or sprig, per shape.", bloom="?name or id", sprig="?name or id")
    def items_list(self, data):
        _, layouts = self._holder({**data, "shape": "both"})
        return {"shapes": {layout.canvas: [
            {"id": self._item_key(i.source), "name": self._item_name(i.source), "visible": i.visible,
             "locked": i.locked, "sprig": self._item_key(i.source) != i.source}
            for i in reversed(layout.items)] for layout in layouts}}  # top of the list first, as in Build

    @action("layout.get", "Where everything in a bloom or sprig sits, per shape, top of the stack first: each item's "
            "place, crop, bounds, its source's own size and its box on the canvas. Sprigs carry what's inside them.",
            bloom="?name or id", sprig="?name or id", shape="?both (default), horizontal or vertical",
            flat="?true: only the things themselves (no sprigs), as they end up on the canvas",
            overlaps="?true: also the pairs of shown things whose boxes overlap")
    def layout_get(self, data):
        from sprigcast.control import layout as lay

        flat = _get(data, "flat", bool, optional=True, default=False)
        want_overlaps = _get(data, "overlaps", bool, optional=True, default=False)
        holder, layouts = self._holder(data)
        sizes = dict(getattr(self.host, "source_sizes", dict)() or {})
        shapes = {}
        for layout in layouts:
            canvas = next((c for c in self.col.canvases if c.id == layout.canvas), None)
            rows = lay.describe(self.col, layout, sizes, self._item_name, self._item_key)
            shapes[layout.canvas] = {
                "canvas": {"width": canvas.width, "height": canvas.height} if canvas is not None else None,
                "items": lay.flatten(rows) if flat else rows,
                **({"overlaps": lay.overlaps(rows)} if want_overlaps else {})}
        return {"bloom" if holder.kind == "show" else "sprig": holder.name, "id": holder.id, "shapes": shapes}

    def _add_to(self, data) -> tuple[Scene, list[Scene]]:
        """Where item.add puts things: a sprig's layouts, or a bloom's own sprig (blooms hold sprigs only)."""
        holder, layouts = self._holder(data)
        if holder.kind == "part":
            return holder, layouts
        inner: list[Scene] = []
        for layout in layouts:
            sprig = self.col.sprig_for_leaf(layout)  # as Build's + picks it (an empty bloom gets its sprig now)
            shape = self.col.shape_for(sprig, layout.canvas)
            if shape.canvas != layout.canvas:
                shape = self.col.add_shape(sprig, layout.canvas, self.col.new_id(f"{sprig.id}-{layout.canvas}"))
            if all(shape.id != s.id for s in inner):
                inner.append(shape)
        return holder, inner

    @action("item.add", "Put a source in a bloom (in its own sprig, as Build's + does: not a group or a plugin's sprig) or a sprig, on top (a plugin starts readable, in a free corner). Answers the item's id.",
            source="name or id", bloom="?bloom to add to", sprig="?sprig to add to",
            shape="?both (default), horizontal or vertical", visible="?true (default) or false")
    def item_add(self, data):
        source = self._source(data, "source")
        visible = _get(data, "visible", bool, optional=True, default=True)
        holder, layouts = self._add_to(data)
        for layout in layouts:
            item = SceneItem(source=source.id, visible=visible)
            self.col.starting_place(item, source.kind, layout)  # a plugin starts readable, as from the + menu
            layout.items.append(item)  # last is on top
        self.host.commit("items")
        return {"item": source.id, "name": source.name, "shapes": [layout.canvas for layout in layouts]}

    def _set_items(self, data, visible: bool | None):
        _, items = self._items(data)
        on = (not any(item.visible for item in items)) if visible is None else visible  # shown anywhere: hide all
        for item in items:
            item.visible = on
        self.host.commit("items")
        return {"visible": on}

    @action("item.show", "Show something inside a bloom or sprig.", item="name or id", bloom="?bloom it's in",
            sprig="?sprig it's in", shape="?both (default), horizontal or vertical")
    def item_show(self, data):
        return self._set_items(data, True)

    @action("item.hide", "Hide something inside a bloom or sprig.", item="name or id", bloom="?bloom it's in",
            sprig="?sprig it's in", shape="?both (default), horizontal or vertical")
    def item_hide(self, data):
        return self._set_items(data, False)

    @action("item.toggle", "Show it if hidden, hide it if shown.", item="name or id", bloom="?bloom it's in",
            sprig="?sprig it's in", shape="?both (default), horizontal or vertical")
    def item_toggle(self, data):
        return self._set_items(data, None)

    @action("item.status", "Whether something inside a bloom or sprig is shown.", item="name or id",
            bloom="?bloom it's in", sprig="?sprig it's in", shape="?both (default), horizontal or vertical")
    def item_status(self, data):
        _, items = self._items(data)
        return {"visible": any(item.visible for item in items)}

    @action("item.place", "Move, size or turn something inside a bloom or sprig (only the fields you give change).",
            item="name or id", bloom="?bloom it's in", sprig="?sprig it's in",
            shape="?both (default), horizontal or vertical", x="?left edge, canvas pixels", y="?top edge",
            scale="?size, 1 = as big as the source", scale_x="?width only, 1 = as wide as the source",
            scale_y="?height only, 1 = as tall as the source", rotation="?degrees clockwise",
            dx="?pixels to move right (negative: left)", dy="?pixels to move down (negative: up)",
            crop="?{left, top, right, bottom} in source pixels (the sides you give change)",
            bounds="?off, fit, fill or stretch: squeeze it into a box", bounds_width="?the box's width, canvas pixels",
            bounds_height="?the box's height", bounds_align="?where the picture sits in its box (top_left ... center ... bottom_right)",
            align="?the point it turns around (top_left ... center ... bottom_right); the picture stays where it is")
    def item_place(self, data):
        from sprigcast.core.scene import ALIGNS, BOUNDS

        holder, items = self._items(data)
        keys = ("x", "y", "scale", "scale_x", "scale_y", "rotation", "dx", "dy")
        values = {key: _get(data, key, float, optional=True) for key in keys}
        crop = _get(data, "crop", dict, optional=True)
        bounds = _get(data, "bounds", str, optional=True)
        box = {key: _get(data, key, float, optional=True) for key in ("bounds_width", "bounds_height")}
        aligns = {key: _get(data, key, str, optional=True) for key in ("bounds_align", "align")}
        more = crop is not None or bounds is not None or any(v is not None for v in (*box.values(), *aligns.values()))
        if all(v is None for v in values.values()) and not more:
            raise _bad("Give x, y, scale, scale_x, scale_y, rotation, dx, dy, crop, bounds or align.")
        if crop is not None:
            if not crop or any(k not in ("left", "top", "right", "bottom") for k in crop):
                raise _bad("crop takes left, top, right and bottom.")
            if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 100_000 for v in crop.values()):
                raise _bad("crop sides are pixels, 0 or more.")
        if bounds is not None and bounds not in BOUNDS:
            raise _bad(f"bounds must be one of {', '.join(BOUNDS)}.")
        for key, value in box.items():
            if value is not None and not 1 <= value <= 100_000:
                raise _bad(f"{key} must be 1 to 100000.")
        for key, value in aligns.items():
            if value is not None and value not in ALIGNS:
                raise _bad(f"{key} must be one of {', '.join(ALIGNS)}.")
        if more:
            sizes = dict(getattr(self.host, "source_sizes", dict)() or {})
            for item in items:
                wide = (box["bounds_width"] or item.bounds_size[0], box["bounds_height"] or item.bounds_size[1])
                mode = bounds if bounds is not None else item.bounds
                if mode != "off" and (bounds is not None or any(v is not None for v in box.values())) \
                        and not (wide[0] > 0 and wide[1] > 0):
                    raise _bad("Give bounds_width and bounds_height with bounds.")
            for item in items:
                if crop is not None:
                    sides = dict(zip(("left", "top", "right", "bottom"), item.crop))
                    sides.update({k: int(v) for k, v in crop.items()})
                    item.crop = (sides["left"], sides["top"], sides["right"], sides["bottom"])
                if box["bounds_width"] is not None or box["bounds_height"] is not None:
                    item.bounds_size = (box["bounds_width"] or item.bounds_size[0],
                                        box["bounds_height"] or item.bounds_size[1])
                if bounds is not None:
                    item.bounds = bounds
                if aligns["bounds_align"] is not None:
                    item.bounds_align = aligns["bounds_align"]
                if aligns["align"] is not None:
                    size = self._size_of(item, sizes)
                    if size:
                        item.set_align(size, aligns["align"])  # the picture stays put; only the pin moves
                    else:
                        item.align = aligns["align"]
        for key in ("scale", "scale_x", "scale_y"):
            if values[key] is not None and not 0.01 <= values[key] <= 100:
                raise _bad(f"{key} must be 0.01 to 100.")
        for item in items:
            if values["scale"] is not None:
                ratio = None if item.scale_y is None or not item.scale else item.scale_y / item.scale
                item.scale = values["scale"]
                item.scale_y = None if ratio is None else values["scale"] * ratio
            if values["scale_x"] is not None or values["scale_y"] is not None:  # stretch: each way on its own
                tall = values["scale_y"] if values["scale_y"] is not None else item.sy
                item.scale = values["scale_x"] if values["scale_x"] is not None else item.scale
                item.scale_y = None if math.isclose(tall, item.scale) else tall
            for key, attr in (("x", "x"), ("y", "y"), ("rotation", "rotation")):
                if values[key] is not None:
                    setattr(item, attr, values[key])
            item.x += values["dx"] or 0.0
            item.y += values["dy"] or 0.0
        self.host.commit("items")
        stretch = values["scale_x"] is not None or values["scale_y"] is not None
        return {"items": [{"x": i.x, "y": i.y, "scale": i.scale, "rotation": i.rotation,
                           **({"scale_x": i.scale, "scale_y": i.sy} if stretch else {}),
                           **({"crop": dict(zip(("left", "top", "right", "bottom"), i.crop)),
                               "bounds": {"mode": i.bounds, "width": i.bounds_size[0], "height": i.bounds_size[1],
                                          "align": i.bounds_align}, "align": i.align} if more else {})}
                          for i in items]}

    def _size_of(self, item: SceneItem, sizes: dict) -> tuple[int, int] | None:
        """An item's source's own size (a sprig: its canvas), or None while it isn't known."""
        from sprigcast.control import layout as lay

        scene = next((sc for sc in self.col.scenes if any(i is item for i in sc.items)), None)
        return lay.source_size(self.col, item, scene.canvas if scene is not None else "", sizes)

    def _placed(self, data: dict[str, Any]) -> tuple[Scene, list[tuple[Scene, SceneItem]]]:
        """Like _items, with the layout each item sits in (for taking one out or copying it)."""
        holder, items = self._items(data)
        return holder, [(scene, item) for item in items for scene in self.col.scenes
                        if any(i is item for i in scene.items)]

    @action("item.lock", "Lock something in place in Build, or unlock it (no locked: toggle).", item="name or id",
            bloom="?bloom it's in", sprig="?sprig it's in", shape="?both (default), horizontal or vertical",
            locked="?true or false")
    def item_lock(self, data):
        _, items = self._items(data)
        locked = _get(data, "locked", bool, optional=True)
        locked = (not items[0].locked) if locked is None else locked
        for item in items:
            item.locked = locked
        self.host.commit("items")
        return {"locked": locked}

    @action("item.transition", "How something inside a bloom or sprig shows or hides: none (it pops), fade, slide "
            "or swipe, from a side, over some ms. Played whenever its eye, a hotkey, a Seed, an app or a sprig's state "
            "shows or hides it. Only the fields you give change.", item="name or id", bloom="?bloom it's in",
            sprig="?sprig it's in", shape="?both (default), horizontal or vertical",
            onShow="?{kind: none/fade/slide/swipe, direction: left/right/up/down, ms}", onHide="?the same, for hiding")
    def item_transition(self, data):
        from pydantic import ValidationError

        from sprigcast.core.scene import LeafTransition

        _, items = self._items(data)
        changes = {}
        for key, field in (("onShow", "show_transition"), ("onHide", "hide_transition")):
            given = _get(data, key, dict, optional=True)
            if given is None:
                continue
            was = getattr(items[0], field) or LeafTransition()
            spec = {"kind": given.get("kind", was.kind), "direction": given.get("direction", was.direction),
                    "duration_ms": given.get("ms", was.duration_ms)}
            try:
                changes[field] = LeafTransition(**spec)
            except ValidationError:
                raise _bad(f"{key}: kind must be none, fade, slide or swipe, direction left, right, up or down, "
                           "and ms a number.", field=key) from None
        if not changes:
            raise _bad("Give onShow, onHide or both.")
        for item in items:
            for field, value in changes.items():
                setattr(item, field, value.model_copy())
        self.host.commit("items")
        out = {}
        for key, field in (("onShow", "show_transition"), ("onHide", "hide_transition")):
            value = getattr(items[0], field) or LeafTransition()
            out[key] = {"kind": value.kind, "direction": value.direction, "ms": value.duration_ms}
        return out

    @action("item.toggleLock", "Lock it if unlocked, unlock it if locked.", item="name or id",
            bloom="?bloom it's in", sprig="?sprig it's in", shape="?both (default), horizontal or vertical")
    def item_toggle_lock(self, data):
        return self.item_lock({k: v for k, v in data.items() if k != "locked"})

    @action("item.remove", "Take something out of a bloom or sprig. Its source stays (source.remove removes that). "
            "A sprig taken out of its last bloom goes too, with what only it used, unless it's filed in a folder, has "
            "Live states or is named elsewhere; sprigsRemoved names those that went.",
            item="name or id", bloom="?bloom it's in", sprig="?sprig it's in",
            shape="?both (default), horizontal or vertical")
    def item_remove(self, data):
        holder, placed = self._placed(data)
        name = self._item_name(placed[0][1].source)
        for scene, item in placed:
            scene.items[:] = [i for i in scene.items if i is not item]
        source = next((s for s in self.col.sources if s.id == placed[0][1].source), None)
        gone: list[str] = []
        if source is not None and source.kind == PART_KIND:
            # A sprig's placement is its own entry, which only item.remove reaches: it goes with its last place
            # (Dew 12-31: six entries were left behind, and source.remove can't see them). The sprig follows the one
            # rule the window's Remove does (user 2027-01-02, "Delete it, with Undo"): out of its last bloom, it goes
            part_id = source.settings.get("scene")
            if self.col.drop_unused_placements():
                log.info("control: item.remove took a sprig out; its placement went too")
            if part_id:
                gone = self.col.drop_unused_part(str(part_id))
                if gone:
                    log.info("control: item.remove took %d sprig(s) out of their last bloom; they went too", len(gone))
        self.host.commit("items")
        out = {"removed": name, "shapes": sorted({scene.canvas for scene, _ in placed})}
        if gone:
            out["sprigsRemoved"] = gone
        return out

    @action("item.duplicate", "Copy something in a bloom or sprig: a new source with the same settings and filters, "
                              "placed the same way, on top. Sprigs can't be copied this way.",
            item="name or id", bloom="?bloom it's in", sprig="?sprig it's in",
            shape="?both (default), horizontal or vertical", name="?the copy's name (default: its name and a number)")
    def item_duplicate(self, data):
        holder, placed = self._placed(data)
        source = next((s for s in self.col.sources if s.id == placed[0][1].source), None)
        if source is None or source.kind == PART_KIND:
            raise _bad("Sprigs can't be copied this way.")
        taken = {s.name for s in self.col.sources if s.kind != PART_KIND}
        name = (_get(data, "name", str, optional=True) or "").strip()
        if name and name in taken:
            raise ApiError("busy", f"There's already a source called {name!r}.", field="name", reason="already_exists")
        n = 2
        while not name:
            name, n = (f"{source.name} {n}" if f"{source.name} {n}" not in taken else ""), n + 1
        copy = source.model_copy(deep=True, update={"id": self.col.new_source_id(source.kind), "name": name})
        for flt in copy.filters:
            flt.id = secrets.token_hex(4)
        self.col.sources.append(copy)
        for scene, item in placed:
            scene.items.append(item.model_copy(deep=True, update={"source": copy.id, "locked": False}))
        self.host.commit("items")
        return {"item": copy.id, "name": copy.name, "shapes": sorted({scene.canvas for scene, _ in placed})}

    @action("item.order", "Bring something forward or send it back.", item="name or id", bloom="?bloom it's in",
            sprig="?sprig it's in", shape="?both (default), horizontal or vertical",
            to="top, bottom, up (one step) or down (one step)")
    def item_order(self, data):
        holder, layouts = self._holder(data)
        wanted = _get(data, "item", str)
        to = _get(data, "to", str)
        if to not in ("top", "bottom", "up", "down"):
            raise _bad("to must be top, bottom, up or down.")
        moved = False
        for layout in layouts:
            for item in [i for i in layout.items if i in self._matching_items([layout], wanted)]:
                at = next(n for n, i in enumerate(layout.items) if i is item)
                layout.items.pop(at)
                new = {"top": len(layout.items), "bottom": 0, "up": at + 1, "down": max(0, at - 1)}[to]
                layout.items.insert(min(new, len(layout.items)), item)  # index 0 draws first (bottom)
                moved = True
        if not moved:
            raise _missing(f"{holder.name!r} has no item {wanted!r}.", "item", wanted)
        self.host.commit("items")

    # Faster setup in Build (2026-12-16): Quick Layout, Start From Other Canvas, a sprig into many blooms -----------
    _LAYOUT_NAMES = {"camCorner": "cam_corner", "gameCam": "game_cam", "justChatting": "just_chatting"}  # noqa: RUF012

    @action("bloom.quickLayout", "Lay a bloom (or sprig) out in one click, as Build's Quick Layout: its camera and its "
            "game, screen or page put in a common place made for each canvas's shape. Everything else stays; "
            "edit.undo puts it back.", layout="camCorner, gameCam or justChatting", bloom="?bloom to lay out",
            sprig="?sprig to lay out", shape="?both (default), horizontal or vertical")
    def bloom_quick_layout(self, data):
        from sprigcast.core import quick_layouts

        wanted = _get(data, "layout", str)
        key = self._LAYOUT_NAMES.get(wanted, wanted)
        if key not in {k for k, _label, _tip in quick_layouts.LAYOUTS}:
            raise _bad("layout must be camCorner, gameCam or justChatting.", field="layout")
        _holder, layouts = self._add_to(data)
        kinds = {c.id: c.kind for c in self.col.sources}
        sizes = dict(getattr(self.host, "source_sizes", dict)() or {})
        moved = {}
        for layout in layouts:
            k, vx, vy, left, top, width, height = self.col.view_region(layout)
            k = k or 1.0
            area = ((left - vx) / k, (top - vy) / k, width / k, height / k)
            moved[layout.canvas] = quick_layouts.arrange(layout, key, area, kinds, sizes)
        if any(moved.values()):
            self.host.commit("items")
        return {"layout": wanted, "moved": moved}

    @action("bloom.startFromCanvas", "Every leaf in one shape of a bloom (or sprig) takes its place from the other "
            "canvas, scaled to fit: a draft to adjust (Build's Start From Other Canvas). edit.undo puts it back.",
            shape="horizontal or vertical: the shape to change", bloom="?bloom", sprig="?sprig")
    def bloom_start_from_canvas(self, data):
        shape = _get(data, "shape", str)
        if shape not in ("horizontal", "vertical"):
            raise _bad("shape must be horizontal or vertical.", field="shape")
        _holder, layouts = self._add_to(data)
        sizes = dict(getattr(self.host, "source_sizes", dict)() or {})
        done = 0
        for layout in layouts:
            others = [s for s in self.col.shapes(self.col.main_part(layout)) if s.canvas != layout.canvas] \
                if layout.kind == "part" else self.col.linked_with(layout.id)[1:]
            if others:
                done += self.col.layout_from(layout, others[0], sizes)
        if done:
            self.host.commit("items")
        return {"placed": done}

    def _sprig_part(self, data) -> Scene:
        return self.col.main_part(self._sprig(data))

    @action("sprig.addToBlooms", "Put a sprig in several blooms at once (Build's Add to Blooms), each on every canvas "
            "it has. A bloom that already shows it, or is inside it, is skipped.",
            sprig="name or id", blooms="the blooms' names or ids")
    def sprig_add_to_blooms(self, data):
        part = self._sprig_part(data)
        names = _get(data, "blooms", list)
        if not names or not all(isinstance(n, str) for n in names):
            raise _bad("blooms must be a list of bloom names.", field="blooms")
        added, skipped = [], []
        for name in names:
            bloom = self._bloom({"bloom": name})
            if bloom.linked_to:
                bloom = next((s for s in self.col.scenes if s.id == bloom.linked_to), bloom)
            put = False
            for member in self.col.linked_with(bloom.id):
                by_id = {c.id: c for c in self.col.sources}
                if self.col.contains(part, member.id) or any(
                        self.col.part_of(by_id[i.source]) is part for i in member.items if i.source in by_id):
                    continue
                config = SourceConfig(id=self.col.new_id("part-src"), kind=PART_KIND, name=part.name,
                                      settings={"scene": part.id})
                self.col.sources.append(config)
                item = SceneItem(source=config.id)
                member.items.append(item)
                canvas = self.col.canvas(self.col.shape_for(part, member.canvas).canvas)
                self.col.fit_start(item, member, (canvas.width, canvas.height), 1.0)
                hug = getattr(self.host, "hug_placed", None)
                if hug is not None:
                    hug(config, part, member)
                put = True
            (added if put else skipped).append(bloom.name)
        if added:
            self.host.commit("scenes")
        return {"sprig": part.name, "added": added, "skipped": skipped}

    @action("sprig.copyForBloom", "Give one bloom (and its twins) its own copy of a sprig, so changing it there "
            "leaves the other blooms that use it alone (Build's edit-once line). Answers the copy's name and id.",
            sprig="name or id", bloom="the bloom that gets the copy")
    def sprig_copy_for_bloom(self, data):
        part = self._sprig_part(data)
        bloom = self._bloom(data)
        if not any(s.kind == "show" and s.id in {m.id for m in self.col.linked_with(bloom.id)}
                   for s in self.col.part_uses(part.id)):
            raise ApiError("not_allowed", f"{bloom.name!r} doesn't show {part.name!r}.", reason="not_in_bloom")
        copy = self.col.copy_sprig_for(part, bloom)
        self.host.commit("scenes")
        return {"sprig": copy.name, "sprigId": copy.id}

    @action("item.swap", "Show another source in a leaf's place, keeping its place, size, turn and its own effects "
            "(Build's Swap With). Both sources stay in the garden.", item="name or id", source="the source to show",
            bloom="?bloom it's in", sprig="?sprig it's in", shape="?both (default), horizontal or vertical")
    def item_swap(self, data):
        _holder, items = self._items(data)
        other = self._source(data, "source")
        sizes = dict(getattr(self.host, "source_sizes", dict)() or {})
        swapped = 0
        for item in items:
            if item.locked or item.source == other.id:
                continue
            size, old = sizes.get(other.id), sizes.get(item.source)
            if size and old and size[0] and size[1] and old[0] and old[1] and not item.bounded:
                shown_w = (old[0] - item.crop[0] - item.crop[2]) * item.scale  # the same width on screen
                item.crop = (0, 0, 0, 0)
                item.scale, item.scale_y = shown_w / size[0], None
            item.source = other.id
            swapped += 1
        if swapped:
            self.host.commit("items")
        return {"source": other.name, "swapped": swapped}

    @action("group.make", "Put some things of a bloom (or of a sprig) in a new group, placed where they were, so "
            "nothing moves on screen (Build's Group). A group is a sprig; group.* and sprig.* act on it alike. "
            "Answers the group's name and id.", items="the things' names or ids, two or more", name="the group's name",
            bloom="?bloom they're in", sprig="?sprig they're in", shape="?horizontal or vertical (default: the first "
            "canvas they're on)")
    def group_make(self, data):
        name = _get(data, "name", str).strip()
        if not name:
            raise _bad("name is empty.", field="name")
        wanted = _get(data, "items", list)
        if len(wanted) < 2 or not all(isinstance(w, str) for w in wanted):
            raise _bad("items must list two or more things by name or id.", field="items")
        layout, indices = self._group_layout(data, wanted)
        if any(layout.items[i].locked for i in indices):
            raise ApiError("not_allowed", "A locked thing can't go in a group: unlock it first.", reason="locked")
        part, _placement = self.col.group(layout, indices, name)
        self.host.commit("scenes")
        return {"group": part.name, "groupId": part.id}

    def _group_layout(self, data: dict[str, Any], wanted: list[str]) -> tuple[Scene, list[int]]:
        """The one layout holding every wanted thing (a bloom's things sit in its own sprig), and their places."""
        holder, layouts = self._holder(data)
        exact = _exact(data, "items")
        tried = []
        for layout in layouts:
            tried.append(layout)
            if data.get("sprig") is None and (sprig := self.col.bloom_sprig(layout)) is not None:
                tried.append(self.col.shape_for(sprig, layout.canvas))
        for layout in tried:
            indices = []
            for w in wanted:
                found = self._matching_items([layout], w, exact)
                at = next((i for i, it in enumerate(layout.items) if found and it is found[0]), None)
                if at is None:
                    break
                indices.append(at)
            else:
                if len(set(indices)) == len(indices):
                    return layout, indices
        raise _missing(f"{holder.name!r} doesn't hold all of {', '.join(wanted)} in one place.", "items",
                       ", ".join(wanted))

    @action("group.ungroup", "Take a group apart where it's placed: its things go straight into the bloom (or "
            "sprig) and its twins, where the group was, looking the same (Build's Ungroup). Other blooms that use "
            "the group keep it; a group nothing uses any more goes. Refused while the group is turned, mirrored, "
            "cropped, in a box, or has its own filters, effects, transitions or Live states.",
            group="name or id", bloom="?bloom it's in", sprig="?sprig it's in",
            shape="?horizontal or vertical (default: the first canvas it's on)")
    def group_ungroup(self, data):
        part = self.col.main_part(self._sprig(data, "group"))
        holder, layouts = self._holder(data)
        tried = []
        for layout in layouts:
            tried.append(layout)
            if data.get("sprig") is None and (sprig := self.col.bloom_sprig(layout)) is not None \
                    and self.col.main_part(sprig) is not part:
                tried.append(self.col.shape_for(sprig, layout.canvas))
        for layout in tried:
            at = next((i for i, it in enumerate(layout.items) if (c := self.col.source_by_id(it.source)) is not None
                       and c.kind == PART_KIND and self.col.part_of(c) is part), None)
            if at is None:
                continue
            if layout.items[at].locked:
                raise ApiError("not_allowed", "The group is locked: unlock it first.", reason="locked")
            try:
                things = self.col.ungroup(layout, at)
            except ValueError as exc:
                raise ApiError("not_allowed", str(exc), reason="cant_ungroup") from None
            self.host.commit("scenes")
            return {"ungrouped": part.name, "items": [self._item_name(t.source) for t in things]}
        raise _missing(f"{holder.name!r} has no group {part.name!r}.", "group", part.name)

    @action("sprigs.list", "Every sprig, its Live states and the state showing.")
    def sprigs_list(self, data):
        return {"sprigs": [{"id": p.id, "name": p.name, "state": p.state, "states": [s.name for s in p.states],
                            "shapes": [s.canvas for s in self.col.shapes(p)]} for p in self.col.parts()]}

    @action("sprig.remove", "Remove a sprig in every shape, and take it out of every bloom. Sources only it used "
            "go too, except sounds (mics, desktop and app sounds), which always stay.", sprig="name or id")
    def sprig_remove(self, data):
        part = self._sprig(data)
        removed = self.col.remove_sprig(part)
        self.host.commit("scenes")
        return {"removed": part.name, "sources_removed": removed}

    @action("sprig.link", "Make a vertical sprig the vertical layout of a horizontal one: it takes the horizontal "
            "sprig's things and settings, keeps where and how big each thing is, and is called \"<name> (Vertical)\". "
            "Only sprigs or groups holding the same kinds of things, in the same order, can be linked.", sprig="name or id (vertical)",
            horizontal="name or id")
    def sprig_link(self, data):
        part, to = self._sprig_part(data), self._sprig_part({**data, "sprig": _get(data, "horizontal", str)})
        try:
            self.col.link_sprig(part, to)
        except ValueError as exc:
            raise ApiError("not_allowed", f"{part.name} can't be linked with {to.name}.", reason="kind") from exc
        self.host.commit("scenes")
        return {"sprig": part.name, "to": to.name}

    def _layout_or_sprig(self, data) -> Scene:
        """A sprig's own layout for another canvas (a linked vertical sprig, "Camera (Vertical)") by its id or name,
        else the sprig: a linked one isn't in the sprig list (Dew, build 13: not found by either)."""
        wanted = _get(data, "sprig", str)
        return next((s for s in self.col.scenes if s.kind == "part" and s.shape_of is not None and (
            s.id == wanted or (not _exact(data, "sprig") and s.name == wanted))), None) or self._sprig(data)

    @action("sprig.unlink", "A linked vertical sprig becomes its own again, with its own copy of each thing "
            "(same settings, same place).", sprig="name or id of the vertical one")
    def sprig_unlink(self, data):
        part = self._layout_or_sprig(data)
        if self.col.linked_sprig(part) is None:
            raise ApiError("not_allowed", f"{part.name} isn't linked.", reason="not_linked")
        self.col.unlink_sprig(part)
        self.host.commit("scenes")
        return {"sprig": part.name}

    @action("sprig.join", "Make one sprig of two (Garden Check's Make One): every bloom that showed `sprig` shows "
            "`into` there instead, each where it was; `into`'s settings win and `sprig` goes.",
            sprig="name or id (goes)", into="name or id (stays)")
    def sprig_join(self, data):
        part, into = self._sprig_part(data), self._sprig_part({**data, "sprig": _get(data, "into", str)})
        if part is into:
            raise ApiError("not_allowed", "That's the same sprig.", reason="same")
        self.col.join_sprig(part, into)
        self.host.commit("scenes")
        return {"joined": part.name, "into": into.name}

    @action("sprig.state", "Switch a sprig to one of its Live states (null: as built).", sprig="name or id",
            state="state name or null")
    def sprig_state(self, data):
        part = self._sprig(data)
        name = data.get("state") or None
        if name is not None and all(s.name != name for s in part.states):
            raise _missing(f"{part.name!r} has no state {name!r}.", "state", name)
        self.col.set_state(part.id, name)
        self.host.commit("states")

    # Sounds ------------------------------------------------------------------------------------

    @action("sounds.list", "Every sound in the mixer with its volume, mute and monitor, and whether ducking is on.")
    def sounds_list(self, data):
        return {"sounds": [self._sound_info(s) for s in self.col.sources if self._has_sound(s)],
                "ducking": bool(self.col.audio.ducking), "soundTypes": self._sound_types()}

    @action("sound.type", "Put a sound in one of your Sound types, as the Sound card's Type does (App Split's "
            "channels and Live's main types follow it). The old name Browser means Web Pages.",
            sound="name or id", type="a type's name (sounds.list soundTypes)")
    def sound_type(self, data):
        from sprigcast.core.scene import OLD_WEB_PAGES, WEB_PAGES

        source = self._sound(data)
        wanted = _get(data, "type", str).strip()
        names = {t["name"].lower(): t["name"] for t in self._sound_types()}
        name = names.get(wanted.lower())
        if name is None and wanted.lower() == OLD_WEB_PAGES.lower():
            name = names.get(WEB_PAGES.lower())  # (user 2026-12-15) Browser is Web Pages now
        if name is None:
            raise _missing(f"No sound type {wanted!r}. sounds.list soundTypes lists them.", "type", wanted)
        return self._set_sound(source, {"group": name})

    def _set_sound(self, source: SourceConfig, changes: dict[str, Any]):
        before = source.settings
        source.settings = {**source.settings, **changes}
        held = getattr(self.host, "sound_changes", None)  # in a batch: logged when it's applied, not before
        if held is not None:
            held.append((source, before))
        else:
            sound_changed(source, before)
        self.host.commit("sound")
        return self._sound_info(source)

    @action("sound.mute", "Mute or unmute a sound (no muted: toggle).", sound="name or id", muted="?true or false")
    def sound_mute(self, data):
        source = self._sound(data)
        muted = _get(data, "muted", bool, optional=True)
        return self._set_sound(source, {"muted": not source.settings.get("muted", False) if muted is None else muted})

    @action("sound.toggle", "Mute it if it's on, unmute it if it's muted.", sound="name or id")
    def sound_toggle(self, data):
        return self.sound_mute({k: v for k, v in data.items() if k != "muted"})

    @action("sound.vodSafe", "Put a sound in or out of the VOD-safe mix (no on: toggle). Places set to VOD-safe sound "
                             "(place.set audio vod) hear it only while it's on: mute the show's music on YouTube while "
                             "Twitch keeps it.", sound="name or id", on="?true or false")
    def sound_vod_safe(self, data):
        from sprigcast.audio.mixer import is_music

        source = self._sound(data)
        on = _get(data, "on", bool, optional=True)
        now = bool(source.settings.get("vod", not is_music(source)))
        return self._set_sound(source, {"vod": not now if on is None else on})

    @action("sound.volume", "Set a sound's volume in dB, or change it by some dB.", sound="name or id",
            db="?new volume, -100 to 26", change="?dB to add (negative to lower)")
    def sound_volume(self, data):
        source = self._sound(data)
        now = float(source.settings.get("volume_db", 0.0))
        if data.get("db") is not None:
            db = _get(data, "db", float)
        elif data.get("change") is not None:
            db = now + _get(data, "change", float)
        else:
            raise _bad("db or change is missing.")
        return self._set_sound(source, {"volume_db": round(max(-100.0, min(26.0, db)), 2)})

    @action("sound.balance", "Left/right: -1 left, 0 middle, 1 right.", sound="name or id", balance="-1 to 1")
    def sound_balance(self, data):
        source = self._sound(data)
        balance = _get(data, "balance", float)
        if not -1 <= balance <= 1:
            raise _bad("balance must be -1 to 1.")
        return self._set_sound(source, {"balance": balance})

    @action("sound.monitor", "Who hears a sound: off (the stream only), on (the stream and your headphones) or only "
                             "(your headphones, never the stream). Monitor Off / On / Only in SprigCast.",
            sound="name or id", mode="off, on or only")
    def sound_monitor(self, data):
        source = self._sound(data)
        mode = _get(data, "mode", str)
        if mode not in MONITOR_WORDS:
            raise _bad("mode must be one of off, on or only.")
        if mode != "off" and source.kind == "audio_output":
            raise ApiError("not_allowed", f"{source.name!r} already plays on your speakers: it can only be off.")
        return self._set_sound(source, {"monitor": MONITOR_WORDS[mode]})

    @action("sound.musicMode", "Music Mode for one sound (music, instruments): it stays stereo, skips the filters "
            "made for speech, never lowers other sounds (ducking), and recordings carry it at 320 kbps.",
            sound="name or id", on="true or false")
    def sound_music_mode(self, data):
        source = self._sound(data)
        on = _get(data, "on", bool)
        self._set_sound(source, {"music_mode": on})
        return {"on": on}

    @action("sound.micFirst", "Lower everything else while your mic talks (ducking).", on="true or false")
    def sound_mic_first(self, data):
        self.col.audio.ducking = _get(data, "on", bool)
        self.host.commit("sound")
        return {"on": bool(self.col.audio.ducking)}

    # Filters -------------------------------------------------------------------------------------

    @action("filters.kinds", "Filter kinds you can add, with their settings and limits.")
    def filters_kinds(self, data):
        from sprigcast.core.filters import filter_kinds

        return {"kinds": [{"kind": k.kind, "label": k.label, "media": k.media,
                           "settings": [{"key": f.key, "label": f.label, "default": f.default, "type": f.kind,
                                         **({"min": f.minimum, "max": f.maximum} if f.kind in ("int", "float") else {}),
                                         **({"choices": [c for c, _ in f.choices]} if f.choices else {})}
                                        for f in k.fields]} for k in filter_kinds()]}

    _OWNER = {"source": "?name or id", "sprig": "?a sprig instead: its filters where it's placed",
              "in": "?with sprig: only where it's placed in this bloom or sprig (both canvases)",
              "shape": "?with sprig: both (default), horizontal or vertical: only its placements on that canvas "
                       "(while it keeps the same filters on both, filters.share, the other canvas follows)"}

    def _filter_owners(self, data) -> list[SourceConfig]:
        """What a filter request is about, narrowed to one canvas by "shape" (see _owners_in_shape)."""
        return self._owners_in_shape(self._all_filter_owners(data), self._shape(data))

    def _owners_in_shape(self, owners: list[SourceConfig], shape: str) -> list[SourceConfig]:
        """A placed sprig's placements on one canvas. A source has one set of filters wherever it's shown, so a
        canvas can't be picked for it; a sprig placed on both canvases can keep its own on each (filters.share)."""
        if shape == "both":
            return owners
        if any(s.kind != PART_KIND for s in owners):
            raise ApiError("not_allowed", "A source's filters are the same on every canvas: shape only picks a "
                                          "canvas for a sprig's filters.", field="shape", reason="source")
        there = {i.source for scene in self.col.scenes if scene.canvas == shape for i in scene.items}
        mine = [s for s in owners if s.id in there]
        if not mine:
            raise ApiError("not_allowed", f"That isn't placed on the {shape} canvas.", field="shape",
                           reason="not_placed")
        return mine

    def _all_filter_owners(self, data) -> list[SourceConfig]:
        """What a filter request is about: a source, or a placed sprig. A sprig has a placement in each bloom and on
        each canvas, each with filters of its own: {"sprig"} is all of them, with "in" the ones in that bloom or
        sprig (every canvas of it). "source" may also be one placement's id."""
        if data.get("sprig") is None:
            wanted = data.get("source")
            placed = next((s for s in self.col.sources if s.kind == PART_KIND and s.id == wanted), None)
            return [placed] if placed is not None else [self._source(data, "source")]
        sprig = self._sprig(data)
        placed = [s for s in self.col.sources if self.col.part_of(s) is sprig]
        holder = data.get("in")
        if holder is not None:
            scene = next((s for s in self.col.scenes if s.id == holder), None) or \
                next((s for s in self.col.scenes if s.name == holder and s.shape_of is None), None)
            if scene is None:
                raise _missing(f"No bloom or sprig called {holder!r}.", "in", holder)
            there = {i.source for s in self.col.scenes
                     if s.id == scene.id or s.shape_of == scene.id or s.linked_to == scene.id for i in s.items}
            placed = [s for s in placed if s.id in there]
        if not placed:
            raise ApiError("not_allowed", f"{sprig.name!r} isn't placed {'there' if holder is not None else 'in any bloom yet'}.")
        return placed

    def _each_owner(self, data, one):
        """Run one(source) for each thing the request is about and save once. A placement the filter isn't on is
        passed over; when none has it, that's the error. Answers what the first one answered."""
        answers, missed = [], None
        for source in self._filter_owners(data):
            try:
                answers.append(one(source))
            except ApiError as error:
                if error.code not in ("not_found", "not_allowed"):
                    raise
                missed = missed or error
                continue
            self.col.share_filters(source)  # a placed sprig's other canvases follow, unless it keeps its own
        if not answers:
            raise missed
        self.host.commit("filters")
        return answers[0]

    @action("filters.list", "A source's or a placed sprig's filters, top to bottom.", **_OWNER)
    def filters_list(self, data):
        source = self._filter_owners(data)[0]
        out: dict[str, Any] = {"filters": [self._filter_info(f) for f in source.filters]}
        if self.col.filter_twins(source):  # a placed sprig with a placement per canvas
            out["same_on_both_canvases"] = self.col.shares_filters(source)
        return out

    @action("filters.share", "A placed sprig: the same filters on both canvases (the usual), or its own on each.",
            on="true or false", **_OWNER)
    def filters_share(self, data):
        on = _get(data, "on", bool)
        owners = [s for s in self._filter_owners(data) if self.col.filter_twins(s)]
        if not owners:
            raise ApiError("not_allowed", "That has one set of filters already: it's the same on every canvas.")
        done: set[str] = set()
        for source in owners:
            if source.id not in done:  # the first of a pair gives the other its filters
                self.col.set_shares_filters(source, on)
                done |= {source.id, *(t.id for t in self.col.filter_twins(source))}
        self.host.commit("filters")
        return {"source": owners[0].name, "same_on_both_canvases": on}

    @action("filter.set", "Turn a filter on or off and/or change some of its settings (others stay).",
            filter="filter name, id or kind", on="?true or false", settings="?{key: value}", **_OWNER)
    def filter_set(self, data):
        on = _get(data, "on", bool, optional=True)
        settings = _get(data, "settings", dict, optional=True)
        if on is None and settings is None:
            raise _bad("Give on, settings or both.")
        return self._each_owner(data, lambda source: self._set_filter(source, data, on, settings))

    def _set_filter(self, source, data, on, settings):
        from sprigcast.core.filters import filter_kind, switch

        found = self._filter(source, data)
        if settings:
            kind = filter_kind(found.kind)
            if kind is not None:
                unknown = set(settings) - {f.key for f in kind.fields}
                if unknown:
                    raise _bad(f"{found.kind} has no setting {', '.join(sorted(unknown))}.")
                _check_filter_settings(kind, settings)
            found.settings = {**found.settings, **settings}
        if on is not None:
            switch(found, on)
        return self._filter_info(found)

    @action("filter.toggle", "Turn a filter on if off, off if on.", filter="name, id or kind", **_OWNER)
    def filter_toggle(self, data):
        on: list[bool] = []  # the first one decides, so a sprig's placements end up the same

        from sprigcast.core.filters import active

        def one(source):
            found = self._filter(source, data)
            on.append(not active(found))  # a Freeze whose time ran out freezes again
            return self._set_filter(source, data, on[0], None)

        return self._each_owner(data, one)

    @action("filter.add", "Add a filter to a source or a placed sprig.", kind="kind from filters.kinds",
            name="?its name", settings="?{key: value}", on="?true (default) or false", **_OWNER)
    def filter_add(self, data):
        from sprigcast.core.filters import filter_kind

        kind = filter_kind(_get(data, "kind", str))
        if kind is None:
            raise _missing("No such filter kind (filters.kinds lists them).", "kind", data.get("kind"))
        name = _get(data, "name", str, optional=True, default=kind.label)
        sent = _get(data, "settings", dict, optional=True, default={})
        _check_filter_settings(kind, sent)
        settings = {**kind.defaults, **sent}
        enabled = _get(data, "on", bool, optional=True, default=True)

        def one(source):
            if kind.media == "video" and any(f.kind == kind.kind for f in source.filters):
                raise ApiError("not_allowed", f"{source.name!r} already has a {kind.label} filter.")
            taken = {f.id for s in self.col.sources for f in s.filters}
            new = Filter(id=new_filter_id(taken), kind=kind.kind, name=name, settings=dict(settings), enabled=enabled)
            source.filters.append(new)
            return self._filter_info(new)

        return self._each_owner(data, one)

    @action("filter.remove", "Remove a filter from a source or a placed sprig.", filter="name, id or kind", **_OWNER)
    def filter_remove(self, data):
        def one(source):
            found = self._filter(source, data)
            source.filters = [f for f in source.filters if f is not found]

        self._each_owner(data, one)

    @action("filter.move", "Move a filter to a new place in the list (0 = top).",
            filter="name, id or kind", index="new position", **_OWNER)
    def filter_move(self, data):
        index = int(_get(data, "index", float))

        def one(source):
            found = self._filter(source, data)
            rest = [f for f in source.filters if f is not found]
            rest.insert(max(0, min(len(rest), index)), found)
            source.filters = rest

        self._each_owner(data, one)

    # Sources -------------------------------------------------------------------------------------

    @action("sources.list", "Every source (cameras, text, browser pages, images, sounds...).")
    def sources_list(self, data):
        return {"sources": [{"id": s.id, "name": s.name, "kind": s.kind, "filters": len(s.filters)}
                            for s in self.col.sources if s.kind != PART_KIND]}

    @action("source.get", "A source's settings.", source="name or id")
    def source_get(self, data):
        source = self._source(data, "source")
        out = {"id": source.id, "name": source.name, "kind": source.kind, "settings": dict(source.settings)}
        now = getattr(self.host, "source_now", lambda _id: None)(source.id)
        out["loaded"] = now is not None  # its bloom has been on screen
        if now:
            out.update({k: now[k] for k in ("state", "size", "cameraSize", "asleep") if k in now})
        return out

    @action("source.set", "Change some of a source's settings: text, a browser page's url, an image file, a color...",
            source="name or id", settings="{key: value}")
    def source_set(self, data):
        source = self._source(data, "source")
        sent = _get(data, "settings", dict)
        settings = _checked_settings(self.col, source.kind, sent)
        before = source.settings
        source.settings = {**source.settings, **settings}
        sound_changed(source, before)
        self.host.commit("sources")
        out = {"id": source.id, "settings": dict(source.settings)}
        if unknown := _unknown_settings(source.kind, sent):
            out["unknown"] = unknown
        return out

    @action("source.new", "Make a source (a browser page, text, image...). Put it in a bloom with item.add.",
            name="name", kind="browser, text, image, color, media...", settings="?{key: value}, e.g. url, width, height")
    def source_new(self, data):
        import sprigcast.sources  # noqa: F401  (registers the built-in kinds)
        from sprigcast.core.source import known_kinds, source_class

        name = _get(data, "name", str).strip()
        kind = _get(data, "kind", str)
        settings = dict(_get(data, "settings", dict, optional=True, default={}))
        if not name:
            raise _bad("name is empty.")
        if kind == PART_KIND or kind not in known_kinds():
            raise _bad(f"kind must be one of {', '.join(sorted(k for k in known_kinds() if k != PART_KIND))}.")
        if any(s.name == name for s in self.col.sources if s.kind != PART_KIND):
            raise ApiError("busy", f"There's already a source called {name!r}.", field="name", reason="already_exists")
        defaults = dict(getattr(source_class(kind), "defaults", None) or {})
        recognized = self._smart_link(kind, settings)
        unknown = _unknown_settings(kind, settings)
        settings = _checked_settings(self.col, kind, settings)
        source = SourceConfig(id=self.col.new_source_id(kind), kind=kind, name=name, settings={**defaults, **settings})
        self.col.sources.append(source)
        self.host.commit("sources")
        out = {"id": source.id, "name": source.name, "kind": kind, "settings": dict(source.settings)}
        if kind == "browser":
            out["recognized"] = recognized
        if unknown:
            out["unknown"] = unknown  # kept, but this kind has no such setting: a misspelling, most likely
        return out

    def _smart_link(self, kind: str, settings: dict[str, Any]) -> dict[str, str] | None:
        """(2026-12-16 smart links) A web page from a known service gets its usual size and sound, as the web page
        card gives it, unless the app sent them. Says which page it took it for, or None."""
        if kind != "browser" or not isinstance(settings.get("url"), str):
            return None
        from sprigcast.app.page_kinds import recognise

        found = recognise(settings["url"])
        if found is None:
            return None
        if "width" not in settings and "height" not in settings:
            canvas = self.col.canvases[0] if self.col.canvases else None
            size = found.size or ((canvas.width, canvas.height) if canvas is not None else None)
            if size:
                settings["width"], settings["height"] = int(size[0]), int(size[1])
        if not {"sound", "mute", "audio_to_mixer"} & set(settings):
            settings["sound"] = found.sound
        return {"page": found.name, "service": found.service}

    @action("source.rotate", "Turn a source to an angle wherever it's shown (0: upright again).",
            source="name or id", degrees="clockwise, -3600 to 3600")
    def source_rotate(self, data):
        source = self._source(data, "source")
        degrees = _get(data, "degrees", float)
        if not -3600 <= degrees <= 3600:
            raise _bad("degrees must be between -3600 and 3600.")
        items = [i for scene in self.col.scenes for i in scene.items if i.source == source.id]
        if not items:
            raise ApiError("not_allowed", f"{source.name!r} isn't in any bloom or sprig yet.")
        for item in items:
            item.rotation = degrees % 360
        self.host.commit("items")
        return {"source": source.name, "degrees": degrees % 360, "items": len(items)}

    def _rename_scene(self, scene: Scene, name: str) -> None:
        name = name.strip()
        if not name:
            raise _bad("name is empty.", field="name")
        rename = getattr(self.host, "rename_scene", None)
        if rename is not None:  # Build's own rename: twins and the bloom's own sprig follow (#1926)
            rename(scene, name)
            return
        scene.name = name
        self.host.commit("scenes")

    @action("bloom.rename", "Give a bloom a new name, as renaming it in Build: its twins on the other canvases that "
            "carried its name follow (\"Main (Vertical)\" becomes \"Stream (Vertical)\"), and so does its own sprig. "
            "A name already taken gets a number. Answers the names it has now.", bloom="name or id", name="new name")
    def bloom_rename(self, data):
        bloom = self._bloom(data)
        if bloom.linked_to:
            bloom = next((s for s in self.col.scenes if s.id == bloom.linked_to), bloom)
        self._rename_scene(bloom, _get(data, "name", str))
        own = self.col.own_sprig_of(bloom)
        return {"bloom": bloom.name, "bloomId": bloom.id,
                "twins": [{"bloom": t.name, "bloomId": t.id} for t in self.col.linked_with(bloom.id)[1:]],
                "sprig": own.name if own is not None else None}

    @action("sprig.rename", "Give a sprig a new name, in every shape and every bloom it's in. A name already taken "
            "gets a number.", sprig="name or id", name="new name")
    def sprig_rename(self, data):
        part = self.col.main_part(self._layout_or_sprig(data))
        self._rename_scene(part, _get(data, "name", str))
        return {"sprig": part.name, "sprigId": part.id}

    @action("source.rename", "Give a source a new name.", source="name or id", name="new name")
    def source_rename(self, data):
        source = self._source(data, "source")
        name = _get(data, "name", str).strip()
        if not name:
            raise _bad("name is empty.")
        if name != source.name:  # in the log: which name an app gave a sound, and when (StreamBridge 2026-11-20)
            log.info("control: an app renamed %s %r -> %r", source.id, source.name, name)
        source.name = name
        self.host.commit("items")

    @action("source.remove", "Remove a source, taking it out of every bloom and sprig it's in.", source="name or id")
    def source_remove(self, data):
        source = self._source(data, "source")
        places = 0
        for scene in self.col.scenes:
            before = len(scene.items)
            scene.items[:] = [i for i in scene.items if i.source != source.id]
            places += before - len(scene.items)
        self.col.sources = [s for s in self.col.sources
                            if s.id != source.id and s.settings.get("capture_of") != source.id]
        self.host.commit("scenes")
        return {"removed": source.name, "places": places}

    @action("source.refresh", "Load a web page source again, now.", source="name or id")
    def source_refresh(self, data):
        source = self._source(data, "source")
        if source.kind != "browser":
            raise _bad(f"{source.name} isn't a web page.")
        running = getattr(self.host, "source_instance", lambda _id: None)(source.id)
        if running is None or not getattr(running, "_open", False):
            raise ApiError("not_allowed", f"{source.name} isn't open right now (it's off screen), so there's "
                                          "nothing to load again. It loads fresh when it's shown.")
        running.reload()
        return {"refreshed": source.name}

    @action("source.standBy", "Show the joke \"Please Stand By\" card in place of a camera, capture card or phone "
            "leaf, or take it down. The stream goes on; the camera stays open (its light stays on) so it comes back "
            "at once. source.changed says when it changes (settings.stand_by).",
            source="name or id", on="?true or false (default: switch it)")
    def source_stand_by(self, data):
        from sprigcast.app import stand_by_menu

        source = self._source(data, "source")
        if not stand_by_menu.can_stand_by(source):
            raise ApiError("not_allowed", f"{source.name} isn't a camera, capture card or phone: it has no Stand By.",
                           reason="kind")
        on = _get(data, "on", bool, optional=True, default=None)
        on = not stand_by_menu.is_on(source) if on is None else on
        if on != stand_by_menu.is_on(source):
            stand_by_menu.set_on(source, on)
            log.info("leaf %s stand by %s (an app)", source.id, "on" if on else "off")
            self.host.commit("sources")
        return {"source": source.name, "on": on}

    # Undo, and several changes as one --------------------------------------------------------------

    @action("edit.undo", "Undo the last change to the garden (as Ctrl+Z in SprigCast).")
    def edit_undo(self, data):
        undo = getattr(self.host, "undo", None)
        if undo is None:
            raise ApiError("not_allowed", "Undo isn't possible here.")
        return {"undone": bool(undo())}

    @action("edit.redo", "Put back the change that was just undone (as Ctrl+Y in SprigCast).")
    def edit_redo(self, data):
        redo = getattr(self.host, "redo", None)
        if redo is None:
            raise ApiError("not_allowed", "Redo isn't possible here.")
        return {"redone": bool(redo())}

    def run_batch(self, steps: list, dry_run: bool = False) -> dict[str, Any]:
        """Several layout changes as one: all of them or none, saved and sent once, as one step for undo.

        They run on a copy of the garden, so the real one is never half changed: only when every step worked is
        the copy put in its place (and then saved and drawn once). dry_run: the copy is thrown away; the answer
        says where things would end up (the layouts the steps name, with overlaps). Only BATCH_ACTIONS may be in
        it: anything that does more than change the garden (go live, take a screenshot) can't be taken back."""
        from sprigcast.core.scene import SceneCollection

        real_host, committed = self.host, []
        if not dry_run and (waiting := getattr(real_host, "undo_now", None)) is not None:
            waiting()  # an earlier change still waiting for its Undo step gets it before this batch changes anything
        copy = SceneCollection.model_validate_json(self.col.to_text())

        class Quiet:  # the host, showing the copy, with saving and redrawing held back
            collection = copy
            sound_changes: list = []

            def __getattr__(self, name):
                if name == "commit_settings":
                    raise AttributeError(name)
                return getattr(real_host, name)

            def commit(self, what: str) -> None:
                committed.append(what)

        results: list[dict[str, Any]] = []
        layouts: list[dict[str, Any]] = []
        self.host = Quiet()
        try:
            for step in steps:
                name = step.get("do") if isinstance(step, dict) else None
                if not isinstance(name, str) or name not in BATCH_ACTIONS:
                    results.append({"ok": False, "error": {
                        "code": "bad_request",
                        "message": f"{name!r} can't be in one step. These can: {', '.join(sorted(BATCH_ACTIONS))}."}})
                    break
                result = answer(self, step)
                if "id" not in step:  # a step's own id comes back with its answer
                    result.pop("id", None)
                results.append(result)
                if not result["ok"]:
                    break
            ok = len(results) == len(steps) and all(r["ok"] for r in results)
            if dry_run and ok:
                asked = []
                for step in steps:
                    key = next((k for k in ("bloom", "sprig") if step.get(k) is not None), None)
                    ref = (key, step[key]) if key else None
                    if ref is not None and ref not in asked:
                        asked.append(ref)
                for key, ref in asked:
                    try:
                        layouts.append(self.layout_get({key: ref, "overlaps": True}))
                    except ApiError:
                        continue  # removed by the steps themselves
        finally:
            self.host = real_host
        applied = ok and not dry_run and bool(committed)
        if applied:
            for source, before in Quiet.sound_changes:
                sound_changed(source, before)
            for name in type(self.col).model_fields:  # in place: everything holding the garden sees the change
                setattr(self.col, name, getattr(copy, name))
            fresh = getattr(real_host, "new_undo_step", None)
            if fresh is not None:
                fresh()  # never merged into the change before it: undo takes back exactly this batch
            replaced = getattr(real_host, "garden_replaced", None)
            if replaced is not None:
                replaced()
            real_host.commit("scenes" if "scenes" in committed else committed[-1])
        out: dict[str, Any] = {"steps": results, "applied": applied}
        if dry_run:
            out.update(dry_run=True, layouts=layouts)
        return out

    # Stream, record, clips -------------------------------------------------------------------------

    def _status(self, status: dict[str, Any] | None) -> dict[str, Any]:
        if status is None:
            return {"on": False}
        return {"on": True, "seconds": round(float(status.get("seconds", 0.0)), 1),
                **{k: v for k, v in status.items() if k != "seconds"}}

    @action("stream.status", "Live or not, for how long, dropped frames, and each place on its own.")
    def stream_status(self, data):
        out = self._status(self.host.stream_status())
        out["places"] = self._places_now()
        return out

    @action("youtube.viewers", "While live on YouTube: how many watch, in all and on each YouTube stream "
            "(read from YouTube at most once a minute; never waits). Not live there or not signed in: live false.")
    def youtube_viewers(self, data):
        from sprigcast.output.youtube_viewers import viewers

        running = getattr(self.host, "stream_places", dict)() or {}
        places = [(o.canvas, o.key_ref) for o in self.col.outputs
                  if o.type == "stream" and o.service == "youtube" and o.id in running]
        return viewers(places)

    # Chat and channel point rewards (2026-12-09). Twitch and Kick answer over the network, so an app's own message
    # waits for them off the window's thread (Later); a web link or a step list gets what SprigCast knows already.

    @action("chat.send", "Say something in chat. It goes out on a helper thread; sent lists where it's going (only places "
            "with a chat connected; none is not_allowed).",
            text="what to say", platform="?twitch, youtube, kick, tiktok or all (default all; all has TikTok while "
            "Tools › Chat › TikFinity sends TikTok chat)",
            room="?YouTube: one live stream's chat (a chat.received line's room); without it each live stream's",
            **{"as": "?me (default) or bot: the Chat bot account where one is signed in there"})
    def chat_send(self, data):
        from sprigcast import chat_bot

        text = _get(data, "text", str).strip()
        if not text:
            raise _bad("text is empty.")
        from sprigcast.chat import tikfinity_send

        platform = _get(data, "platform", str, optional=True, default="all")
        if platform not in ("all", *chat_bot.SAY_PLACES):
            raise _bad("platform must be one of all, twitch, youtube, kick, tiktok.")
        tiktok = tikfinity_send.ready()
        if platform == "tiktok" and not tiktok:
            raise ApiError("not_allowed", "Turn on Send TikTok Chat in Tools › Chat › TikFinity to write in TikTok chat.")
        who = _get(data, "as", str, optional=True, default="me")
        if who not in ("me", "bot"):
            raise _bad("as must be one of me, bot.")
        places = (*chat_bot.PLACES, *(("tiktok",) if tiktok else ())) if platform == "all" else (platform,)
        room = _get(data, "room", str, optional=True, default="").strip()
        if room:
            if platform != "youtube":
                raise _bad("room goes with platform youtube.")
            places = (f"youtube@{room}",)
        # only where the line can go (phone live try 2027-01-01: with no chat connected it said sent on all three, the
        # phone cleared the box, and nothing went out)
        ready = tuple(p for p in places if chat_bot.can_say(p))
        if not ready:
            log.info("control: a chat line wasn't sent: no chat connected for %s", platform if not room else "youtube@")
            raise ApiError("not_allowed", "Not sent: SprigCast isn't connected to that chat.")
        chat_bot.say(text, ready, as_bot=who == "bot")  # TikTok: cut to its 150 characters, 2 parts at most
        return {"sent": list(ready)}

    def _phone_cameras(self) -> list[SourceConfig]:
        from sprigcast.app.phone_camera import is_phone

        return [s for s in self.col.sources if is_phone(s)]

    @action("phone.cameras", "The garden's Phone Camera and Phone Screen leaves (kind camera or screen): where a phone "
            "sends its picture (url, empty without a home network), whether a phone is sending now (live) and whether "
            "one has paired (paired), and the bloom it shows in (bloom: the one on air, else the first holding it).")
    def phone_cameras(self, data):
        from sprigcast.app import phone_camera
        from sprigcast.app.phone_server import stream_caps

        phones = self._phone_cameras()
        caps = stream_caps()
        srv = phone_camera.server() if phones else None
        sending = phones and (self.host.stream_status() is not None or self.host.record_status() is not None)
        on_air = phone_camera.on_air_codes(self.col, bool(sending))
        blooms = phone_camera.blooms_of(self.col, [s.id for s in phones])
        out = []
        for source in phones:
            code = source.settings["phone"]
            session = srv.sessions.get(code)
            kind = "screen" if source.settings.get("phone_kind") == "screen" else "camera"  # a Phone Screen leaf
            out.append({"source": source.name, "sourceId": source.id, "name": source.name, "kind": kind,
                        "url": srv.phone_url(code), "code": code, "fingerprint": srv.fingerprint(),
                        "live": srv.connected(code),
                        "state": "paused" if srv.paused(code) else session.state if session is not None else "",
                        "paired": srv.paired(code), "streamCaps": caps,
                        "battery": _battery(session), "onAir": code in on_air})
            if source.id in blooms:  # the bloom on air showing it, else the first holding it (none: left out)
                out[-1]["bloom"] = blooms[source.id]
            if kind == "camera":
                out[-1]["away"] = _away_state(code)
        from sprigcast.app import phone_usb

        return {"cameras": out, "pcId": (srv or phone_camera.server()).pc_id(),  # (mDNS id=: the app keeps it)
                "usb": phone_usb.usb()}  # a phone reaches this PC by cable (adb reverse): try 127.0.0.1 first

    @action("phone.thumb", "A small picture of a Phone leaf as SprigCast shows it now, for the companion app's leaf "
            "cards (JPEG, base64). Ask while the card is on screen, at most every 10 s.",
            code="the leaf's code (phone.cameras)", maxSide="?its longer side at most this many pixels (default "
            "160, 32-480)")
    def phone_thumb(self, data):
        code = _get(data, "code", str)
        source = next((s for s in self._phone_cameras() if s.settings.get("phone") == code), None)
        if source is None:
            raise _bad("No Phone leaf has that code.", field="code")
        max_side = _get(data, "maxSide", int, optional=True, default=160)
        if not 32 <= max_side <= 480:
            raise _bad("maxSide must be between 32 and 480.", field="maxSide")
        later = self._later("phone_thumb_later")
        if later is None:
            raise ApiError("not_allowed", "Pictures of a Phone leaf aren't possible here.")

        def checked(shot):
            if shot is None:
                raise ApiError("not_allowed", f"{source.name!r} isn't drawing right now, so there's nothing to picture.")
            return shot

        return later(source.id, max_side).map(checked)

    @action("phone.addLeaf", "Add a Phone Camera or Phone Screen leaf to the bloom on air (or the one named), as + Add "
            "does, for a companion app whose garden has none yet. While live or recording it's added hidden, so "
            "viewers don't see it before you do.", kind="?camera (default) or screen", bloom="?bloom to add to")
    def phone_add_leaf(self, data):
        from sprigcast.app import phone_camera

        kind = _get(data, "kind", str, optional=True, default="camera")
        if kind not in ("camera", "screen"):
            raise _bad("kind must be camera or screen.", field="kind")
        if data.get("bloom") is None:
            on_air = (self.col.active_scene(c.id) for c in self.col.canvases)
            bloom = next((s for s in on_air if s is not None and s.kind == "show"), None) or next(
                (s for s in self.col.scenes if s.kind == "show"), None)
            if bloom is None:
                raise ApiError("not_allowed", "The garden has no bloom to add it to yet.")
            data = {**data, "bloom": bloom.id}
        bloom, layouts = self._add_to(data)
        canvas = self.col.canvas(bloom.canvas)
        screen = kind == "screen"
        settings = phone_camera.new_settings(vertical=canvas.height > canvas.width, screen=screen)
        source = SourceConfig(id=self.col.new_source_id("browser"), kind="browser", settings=settings,
                              name=self.col.free_name(phone_camera.leaf_name(settings), "leaf"))
        self.col.sources.append(source)
        visible = self.host.stream_status() is None and self.host.record_status() is None
        for layout in layouts:
            item = SceneItem(source=source.id, visible=visible)
            self.col.starting_place(item, source.kind, layout)
            layout.items.append(item)
        self.host.commit("sources")
        log.info("control: a phone added its own %s leaf%s", kind, "" if visible else " (hidden: on air)")
        return {"source": source.name, "sourceId": source.id, "name": source.name, "kind": kind,
                "code": settings["phone"], "bloom": bloom.name, "visible": visible}

    @action("phone.cameraKey", "A new phone key for a Phone Camera leaf, as typing its pairing code gives: an app "
            "already paired with SprigCast (the companion app) sends its phone's camera without pairing again. The "
            "leaf's Forget phones still cuts it off.", source="name or id of a Phone Camera leaf")
    def phone_camera_key(self, data):
        from sprigcast.app import phone_camera

        source = self._source(data, "source")
        if not phone_camera.is_phone(source):
            raise _bad(f"{source.name!r} isn't a Phone Camera leaf.")
        srv = phone_camera.server()
        code = source.settings["phone"]
        with srv.lock:
            key = srv.new_key(code)
        log.info("control: an app took a phone camera key")
        self._phone_feeds(source)
        return {"url": srv.phone_url(code), "key": key, "fingerprint": srv.fingerprint(), "pcId": srv.pc_id()}

    @action("phone.away", "Camera From Anywhere for one Phone Camera leaf: the phone sends its camera through the "
            "guest link when it's away from home. Answered only on this PC and the home network. on true answers the "
            "secret both sides make the room's names from (the same one while the switch stays on); on false forgets "
            "it and ends the room.", code="the leaf's code (phone.cameras)", on="true to switch it on, false to switch it off")
    def phone_away(self, data):
        from sprigcast.app import phone_away
        from sprigcast.control.who import asker_home

        code = _get(data, "code", str)
        on = _get(data, "on", bool)
        source = next((s for s in self._phone_cameras() if s.settings.get("phone") == code), None)
        if source is None:
            raise _bad("No Phone leaf has that code.", field="code")
        if source.settings.get("phone_kind") == "screen":
            raise _bad(f"{source.name!r} is a Phone Screen leaf: only Phone Camera leaves work from anywhere.",
                       field="code")
        if not asker_home():
            raise ApiError("not_allowed", "Switch Camera From Anywhere on or off from your home network.")
        self._phone_feeds(source)
        away = phone_away.away()
        if on:
            return away.turn_on(code)
        away.turn_off(code)
        return {"on": False}

    @action("phone.update", "The companion app says how its phone is doing, when it changes (at most every 30 s): "
            "its battery, shown on the Phone leaf's pop-up.", code="the leaf's code (phone.cameras)",
            battery="?{pct: 0-100, charging: true/false}",
            paused="?true while the app's Privacy Pause is on: the leaf shows its Stand By card")
    def phone_update(self, data):
        from sprigcast.app import phone_camera

        code = _get(data, "code", str)
        source = next((s for s in self._phone_cameras() if s.settings.get("phone") == code), None)
        if source is None:
            raise _bad("No Phone leaf has that code.", field="code")
        self._phone_feeds(source)
        battery = _get(data, "battery", dict, optional=True, default=None)
        kept = None
        if battery is not None:
            pct, charging = battery.get("pct"), battery.get("charging", False)
            if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not 0 <= pct <= 100:
                raise _bad("battery.pct is a number from 0 to 100.", field="battery")
            kept = (int(round(pct)), bool(charging))
        paused = _get(data, "paused", bool, optional=True, default=None)
        if paused is not None:
            from sprigcast.render import stand_by_frames

            if stand_by_frames.set_paused(code, paused):
                log.info("phone leaf %s: the app %s (Stand By card %s)", code[:4] + "…",
                         "paused" if paused else "goes on", "up" if paused else "down")
        if battery is not None or paused is None:  # (a pause alone says nothing of the battery)
            phone_camera.server().note_status(code, kept)
        return {}

    # phone.streamKeys asks waiting for the person at the PC: paired device key -> {"state", "at", "places", "card"}
    _key_asks: dict[str, dict[str, Any]] = {}  # noqa: RUF012 (shared by every app's session)
    KEY_ASK_S = 60

    def _phone_feeds(self, source) -> None:
        """Remember which paired phone sends its camera to this leaf (Tools → Phone Companion shows it by phone)."""
        device = self._paired_device()
        if device is not None and source.settings.get("phone_kind") != "screen":
            self.caller.pairing.feed(device.key, source.settings["phone"])

    def _paired_device(self) -> Any:
        """The paired device (Settings → Connections) this message came from, or None (a web link, an app that
        signed in with the API password)."""
        caller = getattr(self, "caller", None)
        pairing, key = getattr(caller, "pairing", None), getattr(caller, "key", "")
        return next((d for d in (pairing.devices if pairing is not None else ()) if key and d.key == key), None)

    def _stream_keys(self) -> list[dict[str, Any]]:
        """Twitch, YouTube, Kick and TikTok places with a saved stream key: what Send hands the phone (never logged).
        TikTok has no fixed address, so its place goes with its own server URL, and without one it stays (user
        2027-01-01: the TikTok key is hard to type on the phone)."""
        from sprigcast.output.keys import get_key
        from sprigcast.output.stream import SERVICES

        names = place_names(self.col)
        out, tiktok, no_server = [], 0, 0
        for o in self.col.outputs:
            if o.type != "stream" or o.service not in ("twitch", "youtube", "kick", "tiktok"):
                continue
            key = get_key(o.key_ref)
            if not key:
                continue  # a sign-in-only place (its key comes at Go Live) or no key saved
            service = SERVICES[o.service]
            server = (o.server or "").strip() if o.service == "tiktok" else \
                service.server or o.server or service.default_server
            if not server:
                no_server += 1
                continue
            tiktok += o.service == "tiktok"
            out.append({"place": o.id, "service": o.service, "name": names[o.id], "shape": o.canvas,
                        "server": server, "key": key})
        if tiktok or no_server:
            log.info("phone keys: %d TikTok place%s handed over%s", tiktok, "" if tiktok == 1 else "s",
                     f", {no_server} left out (no server URL saved)" if no_server else "")
        return out

    @action("phone.streamKeys", "The companion app asks for the stream keys saved in SprigCast (Twitch, YouTube, "
            "Kick, TikTok with its server URL), to go live from the phone. Only a paired device can ask, and the PC asks the person first: "
            "the first call shows Send / Don't Send and answers waiting; ask again every 2 s until it answers "
            "places, or declined (Don't Send, or no answer in 60 s).")
    def phone_stream_keys(self, data):
        device = self._paired_device()
        if device is None:
            raise ApiError("not_allowed", "Only a paired device (Settings › Connections) can ask for stream keys.",
                           reason="not_paired")
        asks = NativeApi._key_asks
        ask = asks.get(device.key)
        now = _monotonic()
        if ask is not None and ask["state"] == "waiting" and now - ask["at"] > self.KEY_ASK_S:
            ask["state"] = "declined"
            _close_card(ask.get("card"))
        if ask is None:
            show = getattr(self.host, "ask_send_keys", None)
            if show is None:
                raise ApiError("not_allowed", "SprigCast can't ask about stream keys right now.")
            ask = asks[device.key] = {"state": "waiting", "at": now, "places": None, "card": None}

            def answered(send: bool, ask=ask) -> None:
                if ask["state"] != "waiting":
                    return  # too late: it already said declined
                if not send:
                    ask["state"] = "declined"
                    log.info("control: stream keys not sent (Don't Send)")
                    return
                try:
                    ask["places"] = self._stream_keys()
                except Exception:  # the store couldn't be read: say so as a refusal
                    log.exception("control: stream keys couldn't be read")
                    ask["state"] = "declined"
                    return
                ask["state"] = "sent"
                log.info("control: %d stream keys sent to a paired device", len(ask["places"]))

            ask["card"] = show(device.name or "Your phone", answered)
            return {"waiting": True}
        if ask["state"] == "waiting":
            return {"waiting": True}
        del asks[device.key]
        if ask["state"] == "sent":
            return {"places": ask["places"]}
        raise ApiError("declined", "The stream keys weren't sent (Don't Send was picked, or no one answered).")

    def _caller_name(self) -> str:
        """The asking app's paired name (Settings → Connections), else what it called itself; "" for a web link."""
        caller = getattr(self, "caller", None)
        if caller is None:
            return ""
        pairing, key = getattr(caller, "pairing", None), getattr(caller, "key", "")
        device = next((d for d in (pairing.devices if pairing is not None else ()) if key and d.key == key), None)
        return device.name if device is not None else getattr(caller, "name", "")

    @action("phone.log", "Save the companion app's log lines on this PC (one rolling file per paired device, about "
            "1 MB, in SprigCast's logs folder), so they go into reports and opt-in log sharing with the PC's logs. "
            "Lines are cleaned again with the PC's privacy rules.", lines="up to 500 lines, each up to 2000 characters",
            all="?true: a whole Send Logs Now batch (lines may repeat)")
    def phone_log(self, data):
        from sprigcast.app import phone_logs

        lines = _get(data, "lines", list)
        _get(data, "all", bool, optional=True, default=False)
        if len(lines) > phone_logs.MAX_LINES:
            raise _bad(f"Send at most {phone_logs.MAX_LINES} lines at a time.", field="lines", reason="too_many")
        if not all(isinstance(line, str) for line in lines):
            raise _bad("lines must be text.", field="lines")
        return {"saved": phone_logs.save(self._caller_name() or "app", lines)}

    @action("chat.recent", "The last chat lines (up to 50, oldest first) and how each chat's reading is going. Lines "
            "are kept only while an app asks for chat (events [\"chat\"]).", count="?how many, 1 to 50 (default 50)")
    def chat_recent(self, data):
        from sprigcast.chat import to_apps

        count = _get(data, "count", int, optional=True, default=to_apps.KEEP)
        if not 1 <= count <= to_apps.KEEP:
            raise _bad(f"count must be 1 to {to_apps.KEEP}.")
        return {"lines": to_apps.recent(count), "reading": dict(to_apps.STATES)}

    @action("chat.status", "How reading each chat is going: connected, connecting, failed (why) or off.")
    def chat_status(self, data):
        from sprigcast.chat import to_apps

        return {"places": to_apps.status()}

    @action("chat.checkNow", "You went live from somewhere else (a phone): chats still waiting for a stream to "
            "start look again now instead of at their next check. Ask again 15 to 45 s later too, as SprigCast "
            "does after its own Go Live, since the places take a moment to notice the stream.")
    def chat_check_now(self, data):
        from sprigcast.chat import to_apps

        hub = to_apps.HUB
        if hub is None or not getattr(hub, "readers", None):
            return {"checking": []}
        hub.check_now()
        return {"checking": sorted(hub.readers)}

    def _moderate(self, platform: str, action: str, message: Any, user_id: str, seconds: int = 0) -> Any:
        """Delete, time out or ban as the Chat panel does (chat/moderation.py, on a worker), where the place lets
        you: never on the channel's owner or an announced event."""
        from sprigcast.chat import moderation, to_apps

        if platform not in to_apps.PLACES:
            raise _bad("platform must be one of twitch, youtube, kick.")
        if action not in moderation.POWERS.get(platform, ()):
            raise ApiError("not_allowed", f"{platform.title()} doesn't let SprigCast {action} there yet.",
                           reason="platform")
        if message is not None and ("broadcaster" in message.badges or message.notice):
            raise ApiError("not_allowed", "That's the channel's owner (or an announcement): nothing to do.",
                           reason="owner")
        hub = to_apps.HUB
        channel = hub.names().get(platform) if hub is not None else ""
        if platform == "youtube":  # YouTube works on the live video's chat (the one the line came from)
            channel = (getattr(message, "room", "") if message is not None else "") or \
                getattr(getattr(hub, "readers", {}).get("youtube"), "video", "") or ""
        if not channel:
            raise ApiError("not_allowed", f"SprigCast isn't reading {platform.title()} chat right now.",
                           reason="not_reading")
        message_id = message.id if message is not None else ""
        text = message.text if message is not None else ""

        def job():
            return moderation.act(platform, channel, action, user_id=user_id, message_id=message_id,
                                  seconds=seconds, text=text)

        def done(future):
            try:
                future.result()
            except moderation.NeedsAllow as exc:
                raise ApiError("not_allowed", str(exc), reason="sign_in_again") from None
            except moderation.ModerationError as exc:
                raise ApiError("not_allowed", str(exc) or "That didn't work.", reason="platform") from None
            if hub is not None:  # at once here, as the Chat panel does (the platform says so too)
                (hub._deleted(platform, message_id) if action == "delete" else hub._cleared(platform, user_id))
            ban_id = future.result()
            return {"done": action, **({"banId": ban_id} if action == "ban" and ban_id else {})}

        if self.later_ok:
            return Later(job, done)
        from sprigcast.core import workers

        workers.run(job, name="chat-moderate")
        return {"queued": action}

    def _chat_line(self, data: dict[str, Any]) -> Any:
        from sprigcast.chat import to_apps

        platform, message_id = _get(data, "platform", str), _get(data, "id", str)
        message = to_apps.find(platform, message_id)
        if message is None:
            raise _missing("That chat line is gone or too old (the last 200 are kept).", "id", message_id)
        return message

    @action("chat.delete", "Delete a chat line, where the place lets SprigCast (Twitch, YouTube).",
            platform="twitch, youtube or kick", id="the line's id (chat.received)")
    def chat_delete(self, data):
        message = self._chat_line(data)
        return self._moderate(message.platform, "delete", message, message.user_id)

    @action("chat.timeout", "Time a chatter out (Twitch, YouTube, Kick), as the Chat panel does.",
            platform="twitch, youtube or kick", userId="the chatter's id (chat.received)",
            seconds="how long, 1 to 1209600 (two weeks)")
    def chat_timeout(self, data):
        from sprigcast.chat import to_apps

        platform, user_id = _get(data, "platform", str), _get(data, "userId", str)
        seconds = _get(data, "seconds", int)
        if not 1 <= seconds <= 1209600:
            raise _bad("seconds must be 1 to 1209600.")
        return self._moderate(platform, "timeout", to_apps.by_user(platform, user_id), user_id, seconds)

    @action("chat.ban", "Ban a chatter (Twitch, YouTube, Kick), as the Chat panel does.",
            platform="twitch, youtube or kick", userId="the chatter's id (chat.received)")
    def chat_ban(self, data):
        from sprigcast.chat import to_apps

        platform, user_id = _get(data, "platform", str), _get(data, "userId", str)
        return self._moderate(platform, "ban", to_apps.by_user(platform, user_id), user_id)

    @action("chat.unban", "Undo a chat.ban (the phone's Undo after \"{name} Banned\"). YouTube needs the banId that "
            "chat.ban answered.", platform="twitch, youtube or kick", userId="the chatter's id",
            banId="?YouTube: chat.ban's banId")
    def chat_unban(self, data):
        from sprigcast.chat import moderation, to_apps

        platform, user_id = _get(data, "platform", str), _get(data, "userId", str)
        ban_id = _get(data, "banId", str, True, "")
        if platform not in to_apps.PLACES:
            raise _bad("platform must be one of twitch, youtube, kick.")
        hub = to_apps.HUB
        channel = hub.names().get(platform) if hub is not None else ""
        if platform == "youtube":
            channel = "youtube"  # unban works on the ban's id alone
        if not channel:
            raise ApiError("not_allowed", f"SprigCast isn't reading {platform.title()} chat right now.",
                           reason="not_reading")

        def job():
            moderation.unban(platform, channel, user_id=user_id, ban_id=ban_id)

        def done(future):
            try:
                future.result()
            except moderation.NeedsAllow as exc:
                raise ApiError("not_allowed", str(exc), reason="sign_in_again") from None
            except moderation.ModerationError as exc:
                raise ApiError("not_allowed", str(exc) or "That didn't work.", reason="platform") from None
            log.info("control: %s ban undone from an app", platform)
            return {"undone": True}

        if self.later_ok:
            return Later(job, done)
        from sprigcast.core import workers

        workers.run(job, name="chat-unban")
        return {"queued": True}

    # The phone's Bot tab --------------------------------------------------------------------------------------

    @action("chatbot.list", "The Chat Bot's commands (name with \"!\", about, level everyone/subs/mods, alsoDoes, on, "
            "group, asks user/words), its timed messages (id, name, everyMin, on), timersPaused and Auto Mod's on.")
    def chatbot_list(self, data):
        from sprigcast import chat_bot

        return chat_bot.phone_list()

    @action("chatbot.run", "Run a Chat Bot command as you: Mod level, no cooldown, on each place it's on.",
            command="the command, with or without !", args="?the words after it (a name, a question)")
    def chatbot_run(self, data):
        from sprigcast import chat_bot

        return chat_bot.phone_run(_get(data, "command", str), _get(data, "args", str, True, ""))

    @action("chatbot.timers", "Pause or resume every timed message.", paused="true to pause, false to resume")
    def chatbot_timers(self, data):
        from sprigcast import chat_bot

        paused = chat_bot.set_timers_paused(_get(data, "paused", bool))
        send_event(self, "chatbot.changed", {"timersPaused": paused}, group="chat")
        return {"paused": paused}

    @action("chatbot.games", "Turn the Chat Bot's points games (!roulette, !slots, !coinflip, !duel, !pot, !bigwins) "
            "on or off, or leave on out to read whether they're on.", on="?true to turn them on, false off")
    def chatbot_games(self, data):
        from sprigcast import chat_bot

        on = _get(data, "on", bool, True, None)
        out = chat_bot.set_games_on(on)
        if on is not None:
            send_event(self, "chatbot.changed", {"games": out["on"]}, group="chat")
        return out

    @action("chatbot.unfollows", "Unfollows (Twitch only, private): who stopped following your Twitch channel and "
            "when, from a look at your follower list every 30 minutes while tracking is on. track turns tracking on "
            "or off, checkNow looks again within a second, forget clears one viewer's line (their id) or all.",
            track="?true to track, false to stop", checkNow="?true to look again now",
            forget="?a viewer id from unfollows, or all")
    def chatbot_unfollows(self, data):
        from sprigcast import chat_unfollows

        track = _get(data, "track", bool, optional=True)
        if track is not None:
            chat_unfollows.set_on(track)
        if _get(data, "checkNow", bool, optional=True):
            chat_unfollows.check_now()
        forget = _get(data, "forget", str, optional=True)
        if forget:
            chat_unfollows.forget(None if forget == "all" else forget)
        return chat_unfollows.unfollows()

    @action("sprouts.list", "Your Sprouts (when this happens, do these things): id, name and on; what's running and "
            "who's waiting in line.")
    def sprouts_list(self, data):
        from sprigcast import sprouts

        return {"sprouts": [{"id": s["id"], "name": s["name"], "on": s["on"]} for s in sprouts.all_sprouts()],
                **sprouts.state()}

    def _sprout(self, wanted: str) -> str:
        from sprigcast import sprouts

        rows = sprouts.all_sprouts()
        found = next((s for s in rows if s["id"] == wanted), None) or next((s for s in rows if s["name"] == wanted), None)
        if found is None:
            raise _missing(f"No Sprout called {wanted!r}. sprouts.list lists them.", "sprout", wanted)
        return found["id"]

    @action("sprouts.run", "Start a Sprout, or put it in the line. values: what its {value:name} fill-ins say this time.",
            sprout="name or id", values="?an object, like {\"color\": \"red\"}")
    def sprouts_run(self, data):
        from sprigcast import sprouts

        values = _get(data, "values", dict, optional=True) or {}
        why = sprouts.start_now(self._sprout(_get(data, "sprout", str)), values=dict(list(values.items())[:50]))
        if why:
            raise ApiError("not_allowed", why)
        return sprouts.state()

    @action("sprouts.signal", "Send a signal: every Sprout that waits for it starts (or goes on), with words as its "
            "{message}.", name="the signal's name", words="?what it says")
    def sprouts_signal(self, data):
        from sprigcast import sprouts

        name = _get(data, "name", str)
        return {"started": sprouts.send_signal(name, (_get(data, "words", str, optional=True) or "")[:300])}

    @action("sprouts.values", "The values your Sprouts keep: name, kind (text, whole, decimal, yesno or list), start, "
            "each (every viewer has their own), lasts (always, stream or run), now, and how many viewers have one.")
    def sprouts_values(self, data):
        from sprigcast import sprout_values

        return {"values": sprout_values.rows()}

    @action("sprouts.setValue", "Set a value your Sprouts keep. Sprouts that wait for it to change start.",
            name="the value's name", words="what it is now")
    def sprouts_set_value(self, data):
        from sprigcast import sprouts
        from sprigcast.chat_actions import ActionError

        try:
            return {"now": sprouts.set_value(_get(data, "name", str), _get(data, "words", str))}
        except ActionError as exc:
            raise ApiError("not_allowed", str(exc)) from None

    @action("sprouts.stop", "Stop a Sprout (none named: all of them): what it changed goes back at once.",
            sprout="?name or id", waiting="?true: the ones waiting in line too (their points go back)")
    def sprouts_stop(self, data):
        from sprigcast import sprouts

        wanted = _get(data, "sprout", str, optional=True)
        waiting = _get(data, "waiting", bool, optional=True, default=False)
        return {"stopped": sprouts.stop(self._sprout(wanted) if wanted else "", waiting=waiting)}

    @action("chatbot.quotes", "The quote book (!quote, !addquote): a page of quotes newest first, or those with "
            "search's words (#n: that one). add saves a new one; number with text or game changes that quote; "
            "number with delete true deletes it. Numbers never shift after a delete.",
            search="?words, or #n", offset="?skip this many", limit="?at most this many (50; up to 200)",
            add="?a new quote's words", number="?the quote to change or delete", text="?its new words",
            game="?its game", delete="?true to delete number")
    def chatbot_quotes(self, data):
        from sprigcast import chat_quotes

        changed = None
        try:
            words = _get(data, "add", str, optional=True)
            number = _get(data, "number", int, optional=True)
            if words:
                changed = chat_quotes.add(words, "you", "", _get(data, "game", str, optional=True, default=""))
            elif number is not None and _get(data, "delete", bool, optional=True):
                if not chat_quotes.delete(number):
                    raise _bad(f"There's no quote #{number}.", field="number")
            elif number is not None:
                changed = chat_quotes.edit(number, _get(data, "text", str, optional=True),
                                           _get(data, "game", str, optional=True))
        except ValueError as exc:
            raise _bad(str(exc), field="add" if data.get("add") else "number") from exc
        out = chat_quotes.listing(_get(data, "search", str, True, ""), _get(data, "offset", int, True, 0),
                                  _get(data, "limit", int, True, 50))
        return {**out, "changed": changed}

    # Chat Bot Points and its games (Tools → Chat Bot → Points / Games) ------------------------------------------
    @staticmethod
    def _viewer_row(key: str, row: dict[str, Any]) -> dict[str, Any]:
        return {"user": row.get("name", ""), "platform": key.split(":", 1)[0]}

    def _points_viewer(self, data) -> tuple[str, dict[str, Any]]:
        from sprigcast import chat_bot

        platform = _get(data, "platform", str).strip().lower()
        if platform not in chat_bot.POINT_PLACES:
            raise _bad(f"platform must be one of {', '.join(chat_bot.POINT_PLACES)}.", field="platform")
        user = _get(data, "user", str).strip()
        key = chat_bot._find_viewer(platform, user)
        if not key:
            raise _missing(f"No points yet for {user!r} on {platform}.", "user", user)
        return key, chat_bot._ledger()["viewers"][key]

    @action("points.get", "One viewer's Chat Bot Points: what they have, earned this month and all time, and their "
            "place on this month's board.", platform="twitch, youtube, kick or tiktok", user="their name")
    def points_get(self, data):
        from sprigcast import chat_bot

        key, row = self._points_viewer(data)
        return {**self._viewer_row(key, row), "points": int(row.get("points", 0)), "month": int(row.get("month", 0)),
                "earned": int(row.get("earned", 0)), "rank": chat_bot.rank_of(key)}

    @action("points.top", "The points board, as !top: earned this month (default), all time, or what viewers have "
            "to spend now.", period="?month (default), all or points", count="?1 to 50 (10)")
    def points_top(self, data):
        from sprigcast import chat_bot

        period = _get(data, "period", str, True, "month")
        if period not in ("month", "all", "points"):
            raise _bad("period must be month, all or points.", field="period")
        count = _get(data, "count", int, True, 10)
        if not 1 <= count <= 50:
            raise _bad("count must be 1 to 50.", field="count")
        rows = chat_bot.leaders(period, count)
        return {"period": period, "top": [{"user": r["name"], "platform": r["key"].split(":", 1)[0],
                                           "score": int(r["score"]), "points": int(r["points"])} for r in rows]}

    @action("points.give", "Give a viewer points, or take some with a negative amount, as a moderator's "
            "!givepoints. Answers their new balance.", platform="twitch, youtube, kick or tiktok", user="their name",
            amount="-1000000 to 1000000")
    def points_give(self, data):
        from sprigcast import chat_bot

        key, row = self._points_viewer(data)
        amount = _get(data, "amount", int)
        if not amount or abs(amount) > 1_000_000:
            raise _bad("amount must be -1000000 to 1000000, not 0.", field="amount")
        left = chat_bot.add_points(key, amount, why="the Control API")
        chat_bot.save_points()
        return {**self._viewer_row(key, row), "points": int(left)}

    @action("points.games", "Turn the points games on or off (no on: toggle): all of them, or one game. Answers "
            "whether the games are on and each game's own on.",
            game="?roulette, slots, coinflip, duel or pot (none: every game)", on="?true or false")
    def points_games(self, data):
        from sprigcast import chat_bot, chat_games

        game = _get(data, "game", str, optional=True)
        if game is not None and game not in chat_games.GAMES[:-1]:
            raise _bad("game must be roulette, slots, coinflip, duel or pot.", field="game")
        on = _get(data, "on", bool, optional=True)
        bot = chat_bot.load()
        games = bot["games"]
        if game is None:
            games["enabled"] = (not games["enabled"]) if on is None else on
        else:
            games["on"][game] = (not games["on"][game]) if on is None else on
        bot = chat_bot.save(bot)
        games = bot["games"]
        return {"on": bool(games["enabled"]), "games": {g: bool(games["on"][g]) for g in chat_games.GAMES[:-1]}}

    @action("points.bigWins", "The points games' board, as !bigwins: this month's biggest single wins and the "
            "longest win streak.", count="?1 to 10 (10)")
    def points_big_wins(self, data):
        from sprigcast import chat_bot

        count = _get(data, "count", int, True, 10)
        if not 1 <= count <= 10:
            raise _bad("count must be 1 to 10.", field="count")
        board = chat_bot.games_board("", count)
        return {"wins": [{"user": w["name"], "platform": w["key"].split(":", 1)[0], "best": w["best"]}
                         for w in board["wins"]],
                "streak": None if board["streak"] is None else {"user": board["streak"]["name"],
                                                                "best": board["streak"]["best"]}}

    # The Chat Bot's ticket giveaway and bets (!giveaway, !ticket, !bet), for deck keys (build 7). Nothing is said in
    # chat: the answer carries what !giveaway draw and !bet win would say, and chat.send can say it.
    def _draws(self):
        from sprigcast import chat_bot, chat_draws

        data = chat_bot.load()
        if not data["points"]["enabled"]:
            raise ApiError("not_allowed", "Turn on Chat Bot Points first: giveaways and bets use them.",
                           reason="points_off")
        return chat_draws.one(), chat_bot._draws_wallet(data)

    @staticmethod
    def _giveaway_out(book) -> dict[str, Any]:
        return {"giveaway": book.get()["giveaway"]}

    @action("giveaway.get", "The Chat Bot's ticket giveaway (!giveaway, !ticket): open, cost, most (per viewer), "
            "tickets and people, or null when none runs.")
    def giveaway_get(self, data):
        from sprigcast import chat_draws

        return self._giveaway_out(chat_draws.one())

    @action("giveaway.open", "Open a ticket giveaway, as !giveaway open (a closed one opens again, keeping its "
            "tickets).", cost="?points a ticket (0: free; default the Chat Bot's)",
            most="?most tickets one viewer holds, 1 to 1000 (default the Chat Bot's)")
    def giveaway_open(self, data):
        book, _ = self._draws()
        cost = _get(data, "cost", int, optional=True)
        most = _get(data, "most", int, optional=True)
        if cost is not None and not 0 <= cost <= 1_000_000:
            raise _bad("cost must be 0 to 1000000.", field="cost", reason="out_of_range")
        if most is not None and not 1 <= most <= 1000:
            raise _bad("most must be 1 to 1000.", field="most", reason="out_of_range")
        book.giveaway_open(cost, most)
        return self._giveaway_out(book)

    @action("giveaway.close", "Close the giveaway to new tickets, as !giveaway close (draw still works).")
    def giveaway_close(self, data):
        book, _ = self._draws()
        if not book.giveaway_close():
            raise _missing("No giveaway is running.", "giveaway")
        return self._giveaway_out(book)

    @action("giveaway.draw", "Pick a winner, as !giveaway draw: each ticket one chance (times Sub and VIP luck); "
            "their tickets leave, so drawing again picks another. Answers winner {user, platform, tickets}, or null "
            "when nobody holds a ticket.")
    def giveaway_draw(self, data):
        book, _ = self._draws()
        if book.giveaway is None:
            raise _missing("No giveaway is running.", "giveaway")
        won = book.draw()
        return {"winner": None if won is None else {"user": won["name"], "platform": won["place"],
                                                     "tickets": won["count"]}, **self._giveaway_out(book)}

    @action("giveaway.end", "End the giveaway, as !giveaway end (points spent on tickets stay spent), or with "
            "refund true as !giveaway cancel (every ticket paid back). Answers how many people were still in.",
            refund="?true: give the points back")
    def giveaway_end(self, data):
        book, wallet = self._draws()
        refund = _get(data, "refund", bool, optional=True, default=False)
        if book.giveaway is None:
            raise _missing("No giveaway is running.", "giveaway")
        return {"people": book.giveaway_end(wallet if refund else None), "refunded": refund}

    @staticmethod
    def _bet_out(book) -> dict[str, Any]:
        return {"bet": book.get()["bet"]}

    @action("bet.get", "The Chat Bot's bet (!bet): title, locked, and choices [{name, points, people}], or null "
            "when none runs.")
    def bet_get(self, data):
        from sprigcast import chat_draws

        return self._bet_out(chat_draws.one())

    @action("bet.open", "Open a bet, as !bet open: viewers type !bet 1 100 to put 100 points on the first choice.",
            title="the question, e.g. Will we win?", choices="2 to 5 choices, e.g. [\"Yes\", \"No\"]")
    def bet_open(self, data):
        book, _ = self._draws()
        title = _get(data, "title", str).strip()
        choices = _get(data, "choices", list)
        if not title:
            raise _bad("title can't be empty.", field="title")
        if not all(isinstance(c, str) for c in choices) or not 2 <= len([c for c in choices if c.strip()]) <= 5:
            raise _bad("choices must be 2 to 5 names.", field="choices")
        if not book.bet_open(title, choices):
            raise ApiError("busy", "A bet is running: settle or cancel it first.")
        return self._bet_out(book)

    @action("bet.lock", "Stop new bets, as !bet lock (it still waits to be settled).")
    def bet_lock(self, data):
        book, _ = self._draws()
        if not book.bet_lock():
            raise _missing("No bet is running.", "bet")
        return self._bet_out(book)

    @action("bet.settle", "Say which choice won, as !bet win: the pool is split by what each winner put in (nobody "
            "on it: every bet given back). Answers choice (its name), pool, winners, top {user, points} or null, "
            "and returned.", choice="1 for the first choice")
    def bet_settle(self, data):
        book, wallet = self._draws()
        choice = _get(data, "choice", int)
        if book.bet is None:
            raise _missing("No bet is running.", "bet")
        out = book.bet_settle(choice, wallet)
        if out is None:
            raise _bad(f"choice must be 1 to {len(book.bet['choices'])}.", field="choice", reason="out_of_range")
        top = out["top"]
        return {**out, "top": None if top is None else {"user": top[0], "points": top[1]}}

    @action("bet.cancel", "Cancel the bet, as !bet cancel: every bet given back. Answers how many.")
    def bet_cancel(self, data):
        book, wallet = self._draws()
        if book.bet is None:
            raise _missing("No bet is running.", "bet")
        return {"returned": book.bet_cancel(wallet)}

    @action("chatbot.stats", "Command Stats for this stream (or the last one, until you go live again): commands "
            "{name: {used, top}}, timers {id: times sent}, never (turned-on commands nobody used) and last (the "
            "stream before's).")
    def chatbot_stats(self, data):
        from sprigcast import chat_bot

        return chat_bot.stats()

    @action("chatbot.try", "Test Chat: what the Chat Bot would answer if someone typed this line. Sends nothing, "
            "starts no cooldown, counts nothing. Answers reply, does (what Also Does would do) and why there's no "
            "reply. A reply with a Sap in it reads the site, at most 3 seconds.", text="the chat line, e.g. !uptime",
            platform="?twitch (default), youtube or kick", who="?everyone (default), subscribers, vips or moderators",
            user="?the name it's from")
    def chatbot_try(self, data):
        from sprigcast import chat_bot

        who = _get(data, "who", str, optional=True, default="everyone")
        if who not in chat_bot.TRY_BADGES:
            raise _bad("who must be everyone, subscribers, vips or moderators.", field="who")
        line = (_get(data, "text", str)[:500], _get(data, "platform", str, True, "twitch"), who,
                _get(data, "user", str, True, "Moplet")[:40] or "Moplet")
        if not self.later_ok:
            return chat_bot.try_line(*line)
        from sprigcast import chat_extras

        # A Sap reads the web (up to 3 s), so a connected app's try runs on a helper, with the window things read here.
        taken, on_air, deaths = chat_bot.plugin_words(), chat_extras.blooms_on_air(), chat_bot.deaths_now()
        return Later(lambda: chat_bot.try_line(*line, taken=taken, on_air=on_air, deaths=deaths),
                     lambda future: future.result())

    @action("chatbot.raffle", "The Chat Bot's raffle (viewers type !join): how many are in, and with draw true a "
            "winner from them, which empties the raffle as !raffle does. Nothing is said in chat.",
            draw="?true to pick a winner")
    def chatbot_raffle(self, data):
        import random

        from sprigcast import chat_extras

        draw = _get(data, "draw", bool, optional=True, default=False)
        with chat_extras._LOCK:
            entries = list(chat_extras.STREAM.entries.values())
            if not draw:
                return {"entries": len(entries)}
            if not entries:
                return {"entries": 0, "winner": None}
            name, platform = random.choice(entries)
            chat_extras.STREAM.entries.clear()
        return {"entries": len(entries), "winner": {"user": name, "platform": platform}}

    @action("chatbot.saps", "The Chat Bot's Saps (live data from a website, Chat Bot › Sap): name, site, style, "
            "cacheS, hasKey and preset. Keys and links are never sent.")
    def chatbot_saps(self, data):
        from urllib.parse import urlsplit

        from sprigcast import chat_bot

        out = []
        for sap in chat_bot.load().get("saps") or []:
            out.append({"name": sap.get("name", ""), "site": urlsplit(str(sap.get("url", ""))).hostname or "",
                        "style": sap.get("style", "plain"), "cacheS": sap.get("cache_s", 30),
                        "hasKey": bool(sap.get("has_key")), "preset": sap.get("preset", "")})
        return {"saps": out}

    @action("chatbot.sap", "One Sap field's value as chat would show it, e.g. {sap: \"apex\", field: \"rp.gained\"}. "
            "Answers the last value read at once (never waits on the site) and reads it again in the background "
            "when it's old, so ask again for the newest.", sap="the Sap's name", field="?a field, e.g. rp or rp.high")
    def chatbot_sap(self, data):
        from sprigcast import chat_sap
        from sprigcast.core import workers

        name = _get(data, "sap", str).strip().lower()
        field = _get(data, "field", str, optional=True, default="").strip()
        if name not in chat_sap._saps():
            raise _missing(f"No Sap called {name!r}. chatbot.saps lists them.", "sap", name)
        template = "{sap:" + name + (f".{field}" if field else "") + "|}"
        value = chat_sap.fill(template, lambda link: link, fetch=False)
        workers.run(chat_sap.fill, template, lambda link: link, True, name="chatbot-sap")  # cached: no fetch if fresh
        return {"sap": name, "field": field, "value": value}

    @action("chat.modes.get", "Chat modes where an app may set them (Twitch): slow (seconds, 0 off), followersOnly "
            "(minutes, -1 off), subsOnly, emoteOnly, shield. A place or key that's missing can't be set.")
    def chat_modes_get(self, data):
        from sprigcast import chat_modes

        if self.later_ok:
            return Later(chat_modes.get, lambda future: future.result())
        return {"places": {}}  # it asks the web: only a connected app's own message waits for that

    @action("chat.modes.set", "Change chat modes (others stay). Answers the modes as chat.modes.get.",
            place="?twitch (default: every place that can)", slow="?seconds, 0 off", followersOnly="?minutes, -1 off",
            subsOnly="?true or false", emoteOnly="?true or false", shield="?true or false")
    def chat_modes_set(self, data):
        from sprigcast import chat_modes

        changes = {k: data[k] for k in chat_modes.KEYS if data.get(k) is not None}
        place = _get(data, "place", str, True, "")

        def job():
            return chat_modes.set_modes(changes, place)

        def done(future):
            try:
                out = future.result()
            except ValueError as exc:
                raise _bad(str(exc)) from None
            except Exception as exc:  # noqa: BLE001 (Twitch's words, or a sign-in that's too old)
                raise ApiError("not_allowed", str(exc) or "That didn't work.", reason="platform") from None
            send_event(self, "chat.modes.changed", out, group="chat")
            return out

        if self.later_ok:
            return Later(job, done)
        from sprigcast.core import workers

        def later():
            try:
                job()
            except Exception as exc:  # noqa: BLE001 (logged; nobody waits for the answer)
                log.info("chat modes: not changed (%s)", exc)

        workers.run(later, name="chat-modes")
        return {"queued": True}

    @action("chat.clear", "Clear the whole chat where an app may (Twitch).", place="?twitch (default)")
    def chat_clear(self, data):
        from sprigcast import chat_modes

        place = _get(data, "place", str, True, "")

        def done(future):
            try:
                return future.result()
            except ValueError as exc:
                raise _bad(str(exc)) from None
            except Exception as exc:  # noqa: BLE001
                raise ApiError("not_allowed", str(exc) or "That didn't work.", reason="platform") from None

        if self.later_ok:
            return Later(lambda: chat_modes.clear(place), done)
        from sprigcast.core import workers

        workers.run(chat_modes.clear, place, name="chat-clear")
        return {"queued": True}

    @action("automod.get", "Auto Mod's settings (Tools › Chat › Chat Bot › Auto Mod) and what it has done since SprigCast "
            "opened: matched, acted, failed and held back, and matches by rule.")
    def automod_get(self, data):
        from sprigcast.chat import automod

        mod = automod.one()
        return {"settings": mod.get(), "done": mod.status(), "rules": list(automod.RULES),
                "actions": list(automod.ACTIONS)}

    @action("automod.set", "Change some of Auto Mod's settings (others stay; rules merge one by one). Turning act on "
            "lets it warn, delete, time out or ban on the platform as your account.",
            settings="any object: keys as automod.get gives them")
    def automod_set(self, data):
        from sprigcast.chat import automod

        settings = _get(data, "settings", dict)
        unknown = sorted(set(settings) - set(automod.DEFAULTS) - {"level"})
        if unknown:
            raise _bad(f"unknown settings: {', '.join(unknown)}.")
        applied = automod.one().apply(settings)
        if "on" in settings:
            send_event(self, "chatbot.changed", {"automod": bool(applied.get("on"))}, group="chat")
        return {"settings": applied}

    @action("automod.bans", "Auto Mod's ban log, newest first (kept across restarts): id, when (seconds since 1970), "
            "platform, user, rule, text, places and undone.")
    def automod_bans(self, data):
        from sprigcast.chat import automod

        return {"bans": automod.one().bans()}

    @action("automod.unban", "Undo one of Auto Mod's bans everywhere it was made, as the Recent Bans list's Undo.",
            ban="the ban's id (automod.bans)")
    def automod_unban(self, data):
        from sprigcast.chat import automod

        mod = automod.one()
        ban = _get(data, "ban", str)
        row = next((r for r in mod.bans() if r.get("id") == ban), None)
        if row is None:
            raise _missing(f"No Auto Mod ban {ban!r}.", "ban", ban)
        if row.get("undone"):
            raise ApiError("busy", "That ban was already undone.", reason="already_exists")

        def done(future):
            if not future.result():
                raise ApiError("failed", "Unbanning didn't work everywhere. SprigCast's log says where.")
            return {"undone": True}

        if self.later_ok:
            return Later(lambda: mod.undo(ban), done)
        mod.undo_soon(ban)
        return {"queued": True}

    # Twitch's own moderation (chat/twitch_mod.py): what waits on you, for the phone's Bot tab and other apps -------

    def _twitch_mod_call(self, job, answer):
        """job() on a worker (it calls Twitch); answer() what it gives back, or the reason in words."""
        from sprigcast.chat import moderation

        def done(future):
            try:
                result = future.result()
            except moderation.NeedsAllow as exc:
                raise ApiError("not_allowed", str(exc), reason="sign_in_again") from None
            except moderation.ModerationError as exc:
                raise ApiError("not_allowed", str(exc) or "That didn't work.", reason="platform") from None
            return answer(result)

        if self.later_ok:
            return Later(job, done)
        from sprigcast.core import workers

        workers.run(job, name="twitch-mod")
        return {"queued": True}

    @action("moderation.needs", "What waits on you as a Twitch moderator: held lines, unban requests and suspicious "
            "users (ban evaders, Shared Ban Info), oldest first.")
    def moderation_needs(self, data):
        from sprigcast.chat import twitch_mod

        found = twitch_mod.NEEDS.snapshot()
        return {"held": [_camel(h) for h in found["held"]], "unban": [_camel(u) for u in found["unban"]],
                "suspicious": [_camel(x) for x in found["suspicious"]], "warned": found["warned"]}

    @action("moderation.held", "Allow or deny a line Twitch's AutoMod held in your chat.",
            held="the held line's id (moderation.needs)", allow="true shows it in chat, false keeps it out")
    def moderation_held(self, data):
        from sprigcast.chat import twitch_mod

        held, allow = _get(data, "held", str), _get(data, "allow", bool)
        return self._twitch_mod_call(lambda: twitch_mod.held_answer(held, allow), lambda _r: {"done": True})

    @action("moderation.unban", "Approve (unbans them) or deny an unban request on Twitch.",
            request="the request's id (moderation.needs)", approve="true unbans them",
            note="optional words they see (500 at most)")
    def moderation_unban(self, data):
        from sprigcast.chat import twitch_mod

        request, approve = _get(data, "request", str), _get(data, "approve", bool)
        note = _get(data, "note", str, optional=True, default="")
        return self._twitch_mod_call(lambda: twitch_mod.unban_answer(request, approve, note),
                                     lambda _r: {"done": True})

    @action("moderation.suspicious", "Mark a Twitch chatter monitored or restricted in your chat, or clear the mark.",
            userId="the chatter's Twitch id", status="monitored, restricted or none")
    def moderation_suspicious(self, data):
        from sprigcast.chat import twitch_mod

        user_id, status = _get(data, "userId", str), _get(data, "status", str)
        twitch_status = {"monitored": "ACTIVE_MONITORING", "restricted": "RESTRICTED", "none": ""}.get(status)
        if twitch_status is None:
            raise _bad("status is monitored, restricted or none.")
        return self._twitch_mod_call(lambda: twitch_mod.mark_suspicious(user_id, twitch_status),
                                     lambda _r: {"done": True})

    @action("moderation.warn", "Send a Twitch chatter a warning in your chat: they can't chat again until they "
            "accept it.", userId="the chatter's Twitch id", reason="what they see (500 at most)")
    def moderation_warn(self, data):
        from sprigcast.chat import twitch_mod
        from sprigcast.output import twitch_auth

        user_id, reason = _get(data, "userId", str), _get(data, "reason", str)
        own = str((twitch_auth._load() or {}).get("login") or "")
        if not own:
            raise ApiError("not_allowed", "Connect Twitch first (Settings › Going Live › Destinations).",
                           reason="sign_in_again")
        return self._twitch_mod_call(lambda: twitch_mod.warn(own, user_id, reason), lambda _r: {"done": True})

    @action("moderation.channels", "The Twitch channels your account moderates (not your own), by name.")
    def moderation_channels(self, data):
        from sprigcast.chat import twitch_mod

        return self._twitch_mod_call(twitch_mod.moderated_channels, lambda rows: {"channels": rows})



    # One poll everywhere, Twitch predictions, pins and announcements in Twitch chat, blocked words (chat/polls.py,
    # chat/pins.py, chat/blocked_terms.py) ----------------------------------------------------------------------

    def _chat_tool_call(self, job, answer=lambda r: r):
        from sprigcast.chat.blocked_terms import TermsError
        from sprigcast.chat.pins import PinError
        from sprigcast.chat.polls import PollError

        def done(future):
            try:
                result = future.result()
            except (PollError, PinError, TermsError) as exc:
                raise ApiError("not_allowed", str(exc) or "That didn't work.", reason="platform") from None
            return answer(result)

        if self.later_ok:
            return Later(job, done)
        from sprigcast.core import workers

        workers.run(job, name="chat-tool")
        return {"queued": True}

    @action("poll.start", "Start one poll everywhere you're live: Twitch's and YouTube's own polls, and on Kick and "
            "TikTok chatters type the choice's number. Votes add up into one result.",
            title="the question (60 at most)", choices="2 to 5 choices (25 characters each; YouTube takes 4)",
            seconds="how long, 15 to 1800 (default 120)", places="optional: twitch, youtube, kick, tiktok",
            pointsPerVote="optional: Twitch channel points for each extra vote (0 off)")
    def poll_start(self, data):
        from sprigcast import chat_bot
        from sprigcast.chat import moderation
        from sprigcast.chat.polls import POLLS

        title, choices = _get(data, "title", str), _get(data, "choices", list)
        seconds = int(_get(data, "seconds", (int, float), optional=True, default=120))
        places = _get(data, "places", list, optional=True, default=None)
        points = _get(data, "pointsPerVote", int, optional=True, default=0)
        rooms = chat_bot.youtube_rooms()

        def job():
            videos = moderation.youtube_one_per_chat(rooms) if rooms else []
            return POLLS.start(title, [str(c) for c in choices], seconds, places, points, videos)

        return self._chat_tool_call(job)

    @action("poll.end", "End the running poll everywhere and count it.")
    def poll_end(self, data):
        from sprigcast.chat.polls import POLLS

        return self._chat_tool_call(POLLS.end)

    @action("poll.status", "The running (or last) poll and Twitch prediction: poll {title, choices, totals, byPlace, "
            "winners, open, ends...}, prediction {id, title, outcomes, state, winner}.")
    def poll_status(self, data):
        from sprigcast.chat.polls import POLLS

        return POLLS.status()

    @action("prediction.start", "Start a Twitch prediction (channel points).", title="the question (45 at most)",
            outcomes="2 to 10 outcomes (25 characters each)", seconds="how long guesses are taken, 30 to 1800")
    def prediction_start(self, data):
        from sprigcast.chat.polls import POLLS

        title, outcomes = _get(data, "title", str), _get(data, "outcomes", list)
        seconds = int(_get(data, "seconds", (int, float), optional=True, default=120))
        return self._chat_tool_call(lambda: POLLS.predict(title, [str(o) for o in outcomes], seconds))

    @action("prediction.settle", "Lock the running Twitch prediction (no more guesses), pay out the outcome that won, "
            "or cancel it (points go back).", settle="lock, resolve or cancel",
            outcome="resolve: the winning outcome's id or title")
    def prediction_settle(self, data):
        from sprigcast.chat.polls import POLLS

        how = _get(data, "settle", str)
        if how not in ("lock", "resolve", "cancel"):
            raise _bad("settle is lock, resolve or cancel.")
        winner = _get(data, "outcome", str, optional=True, default="")
        return self._chat_tool_call(lambda: POLLS.settle(how, winner))

    @action("twitch.pin", "Pin a line in your Twitch chat (chat.recent's id), for some seconds or until the stream "
            "ends. Pinning on your stream is chat.pin.", id="the Twitch line's id",
            seconds="optional: 30 to 1800; leave out for until the stream ends")
    def twitch_pin(self, data):
        from sprigcast.chat import pins

        message_id = _get(data, "id", str)
        seconds = int(_get(data, "seconds", (int, float), optional=True, default=0))
        return self._chat_tool_call(lambda: pins.pin(message_id, seconds), lambda _r: {"done": True})

    @action("twitch.unpin", "Unpin the line pinned in your Twitch chat.", id="the pinned line's id")
    def twitch_unpin(self, data):
        from sprigcast.chat import pins

        message_id = _get(data, "id", str)
        return self._chat_tool_call(lambda: pins.unpin(message_id), lambda _r: {"done": True})

    @action("chat.announce", "A Twitch announcement (a highlighted line) in your chat. YouTube and Kick have none.",
            text="what to announce (500 at most)", color="optional: primary, blue, green, orange or purple")
    def chat_announce(self, data):
        from sprigcast.chat import pins

        text = _get(data, "text", str)
        color = _get(data, "color", str, optional=True, default="primary")
        if color not in pins.COLORS:
            raise _bad("color is primary, blue, green, orange or purple.")
        return self._chat_tool_call(lambda: pins.announce(text, color), lambda _r: {"done": True})

    @action("blockedWords.sync", "Make Auto Mod's Blocked Words and Twitch's own blocked terms hold the same words "
            "(nothing is removed from either). Answers toTwitch, fromTwitch and failed (counts).")
    def blocked_words_sync(self, data):
        from sprigcast.chat import blocked_terms

        return self._chat_tool_call(blocked_terms.sync)


    # The Points Shop (viewer_requests.py): Viewer Requests grown into a shop ---------------------------------

    @action("shop.get", "The Points Shop: on, sayInChat, items (each: id, name, cost, about, ok ask|now, also, stock "
            "(-1 no limit), each, cooldown_s, level, places, on) and waiting (bought items waiting for your OK).")
    def shop_get(self, data):
        from sprigcast import viewer_requests

        found = viewer_requests.load()
        return {"on": bool(found.get("enabled")), "sayInChat": bool(found.get("say", True)),
                "items": list(found.get("shop") or []), "waiting": viewer_requests.waiting()}

    @action("shop.set", "Change the Points Shop: on, sayInChat and/or its whole item list (as shop.get gives it).",
            on="optional: the shop is open", sayInChat="optional: yes and no are said in chat",
            shopItems="optional: every item (replaces the list)")
    def shop_set(self, data):
        from sprigcast import viewer_requests

        on = _get(data, "on", bool, optional=True)
        say = _get(data, "sayInChat", bool, optional=True)
        rows = _get(data, "shopItems", list, optional=True)
        if rows is not None:
            viewer_requests.set_shop(rows)
        if on is not None or say is not None:
            viewer_requests.set_settings(enabled=on, say=say)
        return self.shop_get({})

    @action("shop.answer", "Say yes or no to a bought item waiting for your OK (a no gives the points back).",
            waitingId="its n from shop.get's waiting", yes="true: yes")
    def shop_answer(self, data):
        from sprigcast import viewer_requests

        n, yes = _get(data, "waitingId", int), _get(data, "yes", bool)
        done = viewer_requests.approve(n) if yes else viewer_requests.decline(n)
        if not done:
            raise _missing(f"Nothing is waiting with n {n}.", "waitingId", n)
        return {"done": True}

    @action("automod.addDefaults", "Put back SprigCast's own entries missing from one of Auto Mod's lists (the tab's "
            "Add Missing Defaults). Answers what was added.",
            list="bot_phrases, bot_sales, words or sites")
    def automod_add_defaults(self, data):
        from sprigcast.chat import automod

        key = _get(data, "list", str)
        if key not in automod.LIST_DEFAULTS:
            raise _bad("list must be one of bot_phrases, bot_sales, words, sites.", field="list")
        mod = automod.one()
        missing = mod.missing(key)
        if missing:
            mod.apply({key: [*mod.get()[key], *missing]})
        return {"added": missing}

    @action("automod.test", "Which Auto Mod rules a line of chat would break (nothing is done to anyone).",
            text="the words to try")
    def automod_test(self, data):
        from sprigcast.chat import automod

        text = _get(data, "text", str)[:2000]
        broken = automod.one().rules_for(text, user="")
        return {"rules": broken, "words": [automod.RULE_WORDS[r] for r in broken]}

    _pin_until: dict[str, Any] = {}  # noqa: RUF012 (one pin at a time, shared by every app)

    @action("chat.pin", "Pin a chat line on stream with the Pinned message plugin (its card on your bloom), for "
            "some seconds or until chat.unpin.", platform="twitch, youtube or kick", id="the line's id",
            seconds="?how long, 1 to 3600 (default: until unpinned or the plugin's own Unpin after)")
    def chat_pin(self, data):
        message = self._chat_line(data)
        seconds = _get(data, "seconds", int, optional=True, default=0)
        if seconds and not 1 <= seconds <= 3600:
            raise _bad("seconds must be 1 to 3600.")
        pin = _PLUGIN_ACTIONS.get("pin.set")
        if pin is None:
            raise ApiError("plugin_missing", "Add the Pinned message plugin in SprigCast (Tools › Plugins › Store).")
        if message.notice or not message.text:
            raise ApiError("not_allowed", "Only a chatter's line can be pinned.")
        pin.run(self, {"text": message.text, "user": message.user})
        import time as _time

        token = object()
        until = _time.time() + seconds if seconds else None
        NativeApi._pin_until.update(token=token, platform=message.platform, id=message.id)
        out = {"platform": message.platform, "id": message.id, "until": until}
        send_event(self, "chat.pinned", out, group="chat")
        if seconds:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(seconds * 1000, lambda: self._unpin_if(token))
        return out

    def _unpin_if(self, token: object) -> None:
        if NativeApi._pin_until.get("token") is token:
            self._unpin()

    def _unpin(self) -> dict[str, Any]:
        was = dict(NativeApi._pin_until)
        NativeApi._pin_until.clear()
        clear = _PLUGIN_ACTIONS.get("pin.clear")
        if clear is not None:
            clear.run(self, {})
        out = {"platform": was.get("platform", ""), "id": was.get("id", "")}
        send_event(self, "chat.unpinned", out, group="chat")
        return out

    @action("chat.unpin", "Take the pinned chat line down.")
    def chat_unpin(self, data):
        if "pin.clear" not in _PLUGIN_ACTIONS:
            raise ApiError("plugin_missing", "Add the Pinned message plugin in SprigCast (Tools › Plugins › Store).")
        return self._unpin()

    # Stream details (title, category, tags) as the Stream Details card edits them, with Settings → Stream' sign-ins
    def _details_platform(self, data: dict[str, Any]) -> str:
        from sprigcast.output import stream_details as sd

        platform = _get(data, "platform", str)
        if platform not in sd.SERVICES:
            raise _bad("platform must be one of twitch, youtube, kick.")
        if not sd.account(platform):
            raise ApiError("not_allowed", f"Sign in to {sd.LABELS[platform]} in SprigCast (Settings › Going Live › Destinations) to "
                           "change its stream details.", reason="not_signed_in")
        return platform

    def _details_later(self, job: Callable[[], Any], then: Callable[[Any], Any]) -> Later:
        """A web call to the platform: only for a connected app's own message (it answers when the platform does)."""
        from sprigcast.output import stream_details as sd

        if not self.later_ok:
            raise ApiError("not_allowed", "Stream details need a connected app (they wait for the platform's answer).")

        def done(future):
            try:
                value = future.result()
            except sd.NeedsSignIn as exc:
                raise ApiError("not_allowed", str(exc), reason="not_signed_in") from None
            except sd.DetailsError as exc:
                raise ApiError("failed", str(exc)) from None
            return then(value)

        return Later(job, done)

    def _details_keys(self, platform: str) -> tuple[str | None, str | None]:
        """YouTube: the horizontal and vertical places' key names, as the Stream Details card picks them (the
        stream those keys go to is the one edited)."""
        if platform != "youtube":
            return None, None
        from sprigcast.app.stream_details_dialog import places_for

        place = next((p for p in places_for(self.col.outputs) if p.service == "youtube"), None)
        return (place.key_ref, place.vertical_key_ref) if place is not None else (None, None)

    @staticmethod
    def _details_out(platform: str, d: Any) -> dict[str, Any]:
        from sprigcast.output import stream_details as sd

        out: dict[str, Any] = {
            "platform": platform, "title": d.title, "tags": list(d.tags),
            "category": {"id": d.category_id, "name": d.category} if d.category_id or d.category else None,
            "canCategory": platform in ("twitch", "kick"), "canTags": True,
            "limits": {"title": sd.TITLE_MAX[platform],
                       "tags": {"twitch": sd.TWITCH_TAGS_MAX, "kick": sd.KICK_TAGS_MAX}.get(platform),
                       "tagLength": sd.TWITCH_TAG_LEN if platform == "twitch" else None,
                       "tagLetters": sd.YOUTUBE_TAGS_MAX if platform == "youtube" else None}}
        if platform == "youtube":
            out.update(description=d.description, privacy=d.privacy, latency=d.latency, videoCategoryId=d.video_category,
                       videoCategories=[{"id": k, "name": v} for k, v in sd.YOUTUBE_CATEGORIES.items()],
                       # waiting: a stream set up and not live yet; youtubeLive: YouTube shows it live now (Dew
                       # 01-01: waiting said true 45 s in, while Studio showed Live)
                       waiting=bool(d.broadcast_id) and not sd.youtube_is_live(d),
                       youtubeLive=sd.youtube_is_live(d),
                       # what the stream waiting on YouTube really has (privacy is your choice for it), so a script
                       # can check "private" before going live (Dew, build 6); null with nothing waiting
                       youtubePrivacy=(d.youtube_privacy or d.privacy) if d.broadcast_id else None)
        if d.note:
            out["note"] = d.note
        return out

    @action("details.get", "Your stream's title, category and tags on Twitch, YouTube or Kick, as the Stream Details "
            "card shows them (read from the platform with SprigCast's sign-in, Settings › Going Live › Destinations).",
            platform="twitch, youtube or kick")
    def details_get(self, data):
        from sprigcast.output import stream_details as sd

        platform = self._details_platform(data)
        keys = self._details_keys(platform)
        return self._details_later(lambda: sd.load(platform, *keys), lambda d: self._details_out(platform, d))

    @action("details.set", "Change your stream's details on Twitch, YouTube or Kick, as the Stream Details card's "
            "Save does. Only the fields sent change. Answers the details as saved.",
            platform="twitch, youtube or kick", title="?the title (not empty)",
            categoryId="?Twitch, Kick: the category's id (details.categories), \"\" for none",
            tags="?Twitch (up to 10, 25 letters each), YouTube (500 letters in all), Kick (up to 10)",
            description="?YouTube", privacy="?YouTube: public, unlisted or private",
            latency="?YouTube: normal, low or ultraLow (set before the stream starts)",
            videoCategoryId="?YouTube: one of details.get's videoCategories")
    def details_set(self, data):
        from sprigcast.output import stream_details as sd

        platform = self._details_platform(data)
        title = _get(data, "title", str, optional=True)
        if title is not None:
            title = title.strip()
            if not title:
                raise _bad("title can't be empty.", field="title")
            if len(title) > sd.TITLE_MAX[platform]:
                raise _bad(f"{sd.LABELS[platform]} titles are at most {sd.TITLE_MAX[platform]} letters.",
                           field="title", reason="out_of_range")
        category_id = _get(data, "categoryId", str, optional=True)
        if category_id is not None and platform == "youtube":
            raise _bad("YouTube has no category to search: use videoCategoryId.", field="categoryId")
        if category_id and platform == "kick" and not category_id.isdigit():
            raise _bad("Kick's category ids are numbers (details.categories).", field="categoryId")
        tags = _get(data, "tags", list, optional=True)
        if tags is not None:
            if not all(isinstance(t, str) for t in tags):
                raise _bad("tags must be text.", field="tags")
            tags = sd.clean_tags(tags) if platform == "twitch" else sd.split_tags(tags)
            problem = {"twitch": sd.tag_problem, "kick": sd.kick_tag_problem}.get(platform, sd.youtube_tag_problem)(tags)
            if problem:
                raise _bad(problem, field="tags", reason="out_of_range")
        youtube_only = {k: _get(data, k, str, optional=True)
                        for k in ("description", "privacy", "latency", "videoCategoryId")}
        if platform != "youtube" and any(v is not None for v in youtube_only.values()):
            raise _bad("description, privacy, latency and videoCategoryId are YouTube's.")
        if youtube_only["latency"] is not None and youtube_only["latency"] not in sd.LATENCY:
            raise _bad("latency must be one of normal, low, ultraLow.", field="latency")
        if youtube_only["privacy"] is not None and youtube_only["privacy"] not in sd.PRIVACY:
            raise _bad("privacy must be one of public, unlisted, private.", field="privacy")
        video_category = youtube_only["videoCategoryId"]
        if video_category and video_category not in sd.YOUTUBE_CATEGORIES:
            raise _bad("videoCategoryId must be one of details.get's videoCategories.", field="videoCategoryId")
        keys = self._details_keys(platform)

        def job():
            details = sd.load(platform, *keys)  # what's there now, so fields not sent stay as they are
            if title is not None:
                details.title = title
            if category_id is not None:
                details.category_id = category_id
                details.category = details.category if category_id else ""
            if tags is not None:
                details.tags = tags
            elif platform == "kick":
                details.keep_tags = True  # only what was sent changes: the channel's tags stay
            if youtube_only["description"] is not None:
                details.description = youtube_only["description"]
            if youtube_only["privacy"] is not None:
                details.privacy = youtube_only["privacy"]
            if youtube_only["latency"] is not None:
                details.latency = youtube_only["latency"]
            if video_category is not None:
                details.video_category = video_category
            if not details.title.strip():
                raise sd.DetailsError("Add a title.")
            saved = sd.save(platform, details, "", keys[0])
            # a new category: read back, so the answer names it (the platform knows its name, not the id sent)
            if tags is not None and platform == "kick":
                # Kick's tag rules aren't in its API docs: read back what it kept and say so when it differs
                kept = sd.load(platform, *keys)
                if [t.lower() for t in kept.tags] != [t.lower() for t in tags] and not kept.unread:
                    log.info("details: Kick kept %d of the %d tags sent", len(kept.tags), len(tags))
                return kept
            return sd.load(platform, *keys) if category_id and platform != "youtube" else saved

        return self._details_later(job, lambda d: self._details_out(platform, d))

    @action("details.categories", "Categories on Twitch or Kick matching what was typed (2 letters or more), for "
            "details.set's categoryId.", platform="twitch or kick", query="what was typed")
    def details_categories(self, data):
        from sprigcast.output import stream_details as sd

        platform = self._details_platform(data)
        if platform == "youtube":
            raise _bad("YouTube's categories are details.get's videoCategories.", field="platform")
        query = _get(data, "query", str)
        return self._details_later(lambda: sd.search_categories(platform, query),
                                   lambda found: {"categories": [{"id": i, "name": n} for i, n in found]})

    def _rewards(self, platform: str, then: Callable[[list[Any]], Any]) -> Any:
        """then(the platform's rewards), read fresh when this answer may wait, else the last ones read."""
        from sprigcast import rewards

        if platform not in ("twitch", "kick"):
            raise _bad("platform must be one of twitch, kick.")
        if self.later_ok:
            def done(future):
                try:
                    return then(future.result())
                except rewards.RewardError as exc:
                    raise ApiError("failed", str(exc)) from None
            return Later(lambda: rewards.list_rewards(platform), done)
        return then(list(rewards.LAST.get(platform) or []))

    @staticmethod
    def _reward_info(r: Any) -> dict[str, Any]:
        return {"reward": r.title, "rewardId": r.id, "platform": r.platform, "cost": r.cost, "on": r.enabled,
                "paused": r.paused, "mine": r.ours, "prompt": r.prompt, "needsInput": r.ask_text,
                "cooldownSeconds": r.cooldown_s, "maxPerStream": r.max_per_stream, "maxPerViewer": r.max_per_viewer,
                "skipQueue": r.skip_queue, "color": r.color}

    @action("rewards.list", "Your channel point rewards on Twitch or Kick, SprigCast's own (mine) first.",
            platform="?twitch (default) or kick")
    def rewards_list(self, data):
        platform = _get(data, "platform", str, optional=True, default="twitch")
        return self._rewards(platform, lambda found: {"rewards": [self._reward_info(r) for r in found]})

    def _reward_pause(self, data: dict[str, Any], paused: bool | None) -> Any:
        from sprigcast import rewards

        platform = _get(data, "platform", str, optional=True, default="twitch")
        wanted = _exact(data, "reward")
        name = _get(data, "reward", str)

        def change(found: list[Any]) -> Any:
            match = [r for r in found if r.id == name] if wanted else \
                [r for r in found if r.id == name] or [r for r in found if r.title.lower() == name.lower()]
            if not match:
                raise _missing(f"No {platform} reward called {name!r}"
                               + ("" if found else " (open Tools › Chat › Rewards once, or ask from a connected app)")
                               + ".", "reward", name)
            reward = match[0]
            if not reward.ours:
                raise ApiError("not_allowed", f"Another app made {reward.title!r}, so only that app can pause it.",
                               reason="not_mine")
            reward.paused = (not reward.paused) if paused is None else paused
            from sprigcast.core import workers

            workers.run(rewards.save, reward, name="reward-pause")
            return {"reward": reward.title, "rewardId": reward.id, "paused": reward.paused}
        return self._rewards(platform, change)

    @action("reward.pause", "Pause one of SprigCast's rewards: viewers see it but can't redeem it.",
            reward="name or id", platform="?twitch (default) or kick")
    def reward_pause(self, data):
        return self._reward_pause(data, True)

    @action("reward.resume", "Let viewers redeem a paused reward again.", reward="name or id",
            platform="?twitch (default) or kick")
    def reward_resume(self, data):
        return self._reward_pause(data, False)

    @action("reward.toggle", "Pause a reward if it's open, open it if it's paused.", reward="name or id",
            platform="?twitch (default) or kick")
    def reward_toggle(self, data):
        return self._reward_pause(data, None)

    @action("viewers.counts", "While live: how many watch on each platform (YouTube, Twitch, Kick), read at most "
            "once a minute; never waits. A platform not live: live false; viewers null: no number yet.")
    def viewers_counts(self, data):
        from sprigcast.output.viewer_counts import counts

        running = getattr(self.host, "stream_places", dict)() or {}
        live_on: dict[str, list] = {}
        for o in self.col.outputs:
            if o.type == "stream" and o.id in running and o.service:
                live_on.setdefault(o.service, []).append((o.canvas, o.key_ref))
        return counts(live_on)

    def _places_now(self) -> list[dict[str, Any]]:
        """Each place: id, name, on (sending now), reconnecting, seconds, skipped and frames."""
        running = getattr(self.host, "stream_places", dict)() or {}
        names = place_names(self.col)
        out = []
        for o in self.col.outputs:
            if o.type != "stream":
                continue
            now = running.get(o.id)
            out.append({"id": o.id, "name": names[o.id], "service": o.service, "shape": o.canvas,
                        "state": place_state(now), "reconnects": int(now.get("reconnects", 0)) if now else 0,
                        "on": now is not None, "reconnecting": bool(now and now.get("reconnecting")),
                        "seconds": round(float(now.get("seconds", 0.0)), 1) if now else 0.0,
                        "skipped": int(now.get("skipped", 0)) if now else 0,
                        "frames": int(now.get("frames", 0)) if now else 0})
        return out

    def _place(self, data) -> Any:
        wanted = _get(data, "place", str)
        output = find_place(self.col, wanted)
        if output is not None and _exact(data, "place") and output.id != wanted \
                and f"sprigcast:{output.id}" != wanted:
            output = None
        if output is None:
            raise _missing(f"No place {wanted!r}.", "place", wanted)
        return output

    @action("place.stop", "While live: stop sending to one place (the others keep going; the last one ends the "
            "stream).", place="id from places.list")
    def place_stop(self, data):
        output = self._place(data)
        if self.host.stream_status() is None:
            raise ApiError("not_allowed", "Not live.")
        problem = self.host.stop_place(output.id)
        if problem:
            raise ApiError("not_allowed", problem)
        return {"places": self._places_now()}

    @action("place.start", "While live: start sending to one more place (switched on for next time too).",
            place="id from places.list")
    def place_start(self, data):
        output = self._place(data)
        if self.host.stream_status() is None:
            raise ApiError("not_allowed", "Not live: use stream.start.")
        problem = self.host.start_place(output.id)
        if problem:
            raise ApiError("not_allowed", problem)
        if not output.enabled:
            output.enabled = True
            log.info("places: an app switched %s (%s) on (place.start)", output.id, output.service or "custom")
            self.host.commit("places")
        return {"places": self._places_now()}

    def _start(self, start, data, what: str) -> dict[str, Any]:
        """stream.start / record.start: never waits on a pop-up in SprigCast. If the Stream doctor (or low space)
        would ask first, nothing starts and the answer is doctor_warnings with the list; force: true goes ahead."""
        force = _get(data, "force", bool, optional=True, default=False)
        out = start(force=True) if force else start()
        if isinstance(out, dict):
            warnings = list(out.get("warnings", []))
            if not out.get("started"):
                raise ApiError("doctor_warnings", f"Not {what}: " + " ".join(warnings) + " Send force: true to go ahead.",
                               warnings=warnings)
            return {"on": True, "warnings": warnings}
        if out:
            raise ApiError("not_allowed", out)
        return {"on": True}

    @action("stream.start", "Go live to every place that's switched on; the answer lists them (places). If the "
            "Stream doctor would warn first, nothing starts: doctor_warnings lists them. places: the ids you expect "
            "to go live; if the places switched on differ, nothing starts (places_differ lists them).",
            force="?true: go live past the doctor's warnings",
            places="?list of place ids from places.list: go live only if exactly these are switched on")
    def stream_start(self, data):
        if self.host.stream_status() is not None:
            raise ApiError("busy", "Already live.", reason="already_running")
        going = [{"id": o.id, "service": o.service, "shape": o.canvas}
                 for o in self.col.outputs if o.type == "stream" and o.enabled]
        expected = _get(data, "places", list, optional=True)
        if expected is not None:
            if not all(isinstance(p, str) for p in expected):
                raise _bad("places must be a list of place ids.")
            if set(expected) != {p["id"] for p in going}:
                # A place switched on earlier and forgotten would go live with the rest (PC test 2026-11-18).
                raise ApiError("places_differ", "Not live: the places switched on aren't the ones asked for: "
                               + (", ".join(p["service"] or p["id"] for p in going) or "none") + ".",
                               places=going)
        out = self._start(self.host.start_stream, data, "live")
        out["places"] = going
        return out

    @action("stream.stop", "End the stream.")
    def stream_stop(self, data):
        if self.host.stream_status() is None:
            raise ApiError("not_allowed", "Not live.")
        self.host.stop_stream()
        return {"on": False}  # it ends a moment later (stream.changed follows); nothing more goes out

    @action("stream.toggle", "Go live, or end the stream (going live answers like stream.start).",
            force="?true: go live past the doctor's warnings")
    def stream_toggle(self, data):
        if self.host.stream_status() is None:
            return self.stream_start(data)
        self.host.stop_stream()
        return {"on": False}

    @action("places.list", "Where the stream goes (Twitch, YouTube...), each one's shape and if it's on.")
    def places_list(self, data):
        from sprigcast.output.stream import SERVICES

        out = []
        names = place_names(self.col)
        for o in self.col.outputs:
            if o.type != "stream":
                continue
            service = SERVICES.get(o.service or "custom", SERVICES["custom"])
            why = getattr(self.host, "place_problem", lambda _id: None)(o.id)
            place = {"id": o.id, "service": o.service, "shape": o.canvas, "on": o.enabled, "bitrateKbps": o.bitrate_kbps,
                     "audio": o.audio,
                     "name": service.label, "fullName": names[o.id], "ready": why is None, "problem": why}
            canvas = next((c for c in self.col.canvases if c.id == o.canvas), None)
            size = o.size or ((canvas.width, canvas.height) if canvas is not None else None)
            place["size"] = list(size) if size else None  # what is sent: the place's own, else its shape's
            place["fps"] = o.fps or (canvas.fps if canvas is not None else None)
            if o.service == "twitch":
                place["enhanced"] = o.enhanced  # only where the service has it (Twitch)
                # 0: Twitch decides (Dew, build 6: a deck could switch Enhanced but not cap it)
                place["enhancedMaxKbps"] = o.enhanced_max_kbps
                place["enhancedMaxTracks"] = o.enhanced_max_tracks
            if SERVICES.get(o.service or "custom", SERVICES["custom"]).bandwidth_test:
                place["bandwidth_test"] = o.bandwidth_test  # only where the service has a test mode (Twitch)
            out.append(place)
        return {"places": out}

    @action("place.set", "Switch a place on or off for the next Go live, and/or its test mode (Twitch: the stream "
            "reaches Twitch but viewers never see it).", place="id from places.list", on="?true or false",
            bandwidth_test="?true or false (only places whose service has a test mode)",
            bitrateKbps="?500 to 50000: its bitrate for the next Go live",
            audio="?stream (everything) or vod (VOD-safe: less the sounds kept out of VODs)",
            enhanced="?Twitch: Enhanced Broadcasting on or off (true or false), where this computer has it",
            enhancedMaxKbps="?Twitch, with Enhanced: 0 to 100000, the most bandwidth for all qualities (0: Twitch "
                            "decides)",
            enhancedMaxTracks="?Twitch, with Enhanced: 0 to 5, the most qualities to send (0: Twitch decides)")
    def place_set(self, data):
        from sprigcast.core import systems
        from sprigcast.output.stream import SERVICES

        output = self._place(data)
        on = _get(data, "on", bool, optional=True)
        test = _get(data, "bandwidth_test", bool, optional=True)
        kbps = _get(data, "bitrateKbps", int, optional=True)
        audio = _get(data, "audio", str, optional=True)
        enhanced = _get(data, "enhanced", bool, optional=True)
        max_kbps = _get(data, "enhancedMaxKbps", int, optional=True)
        max_tracks = _get(data, "enhancedMaxTracks", int, optional=True)
        if all(v is None for v in (on, test, kbps, audio, enhanced, max_kbps, max_tracks)):
            raise _bad("Give on, bandwidth_test, bitrateKbps, audio, enhanced, enhancedMaxKbps and/or "
                       "enhancedMaxTracks.")
        if (enhanced, max_kbps, max_tracks) != (None, None, None) and output.service != "twitch":
            raise _bad("Enhanced Broadcasting is Twitch's.", field="enhanced")
        if enhanced and not systems.has("enhanced_broadcasting"):
            raise ApiError("not_allowed", "Enhanced Broadcasting needs Windows with an NVIDIA card.",
                           field="enhanced", reason="platform")
        if max_kbps is not None and not 0 <= max_kbps <= 100000:
            raise _bad("enhancedMaxKbps must be 0 to 100000.", field="enhancedMaxKbps", reason="out_of_range")
        if max_tracks is not None and not 0 <= max_tracks <= 5:
            raise _bad("enhancedMaxTracks must be 0 to 5.", field="enhancedMaxTracks", reason="out_of_range")
        if audio is not None and audio not in ("stream", "vod"):
            raise _bad("audio must be stream or vod.")
        if kbps is not None and not 500 <= kbps <= 50000:
            raise _bad("bitrateKbps must be 500 to 50000.")
        service = SERVICES.get(output.service or "custom", SERVICES["custom"])
        if test is not None and not service.bandwidth_test:
            raise _bad(f"{service.label} has no test mode.")
        if self.host.stream_status() is not None:
            raise ApiError("busy", "End the stream to change where it goes.")
        if on is not None:
            if output.enabled != on:
                log.info("places: an app switched %s (%s) %s for the next Go live", output.id,
                         output.service or "custom", "on" if on else "off")
            output.enabled = on
        if test is not None:
            output.bandwidth_test = test
        if kbps is not None:
            output.bitrate_kbps = kbps
        if audio is not None:
            output.audio = audio
        if enhanced is not None:
            if output.enhanced != enhanced:
                log.info("place %s: Enhanced Broadcasting %s (an app)", output.id, "on" if enhanced else "off")
            output.enhanced = enhanced
        if max_kbps is not None:
            output.enhanced_max_kbps = max_kbps
        if max_tracks is not None:
            output.enhanced_max_tracks = max_tracks
        self.host.commit("places")

    # App Split (Tools → Sound → App Split): Music, SFX, TTS and Voice, each with the apps and devices put in it -------
    def _split_channel(self, data) -> str:
        from sprigcast.audio import split

        wanted = _get(data, "channel", str).strip()
        name = next((c for c in split.SPLIT_CHANNELS if c.lower() == wanted.lower()), None)
        if name is None:
            raise _missing(f"No App Split channel {wanted!r}: Music, SFX, TTS or Voice.", "channel", wanted)
        return name

    def _split_info(self) -> dict[str, Any]:
        from sprigcast.audio import split

        col = self.col
        out = []
        for ch in split.split_channels(col):
            members = [col.source(i) for i in ch.sounds]
            out.append({"name": ch.name, "on": split.is_on(col, ch.name), "mode": ch.mode, "mixed": ch.mixed,
                        "streamDb": float(members[0].settings.get("volume_db", 0.0) or 0.0) if members else 0.0,
                        "headphoneDb": ch.headphone_db, "apps": list(ch.apps),
                        "devices": [{"device": d, "soundId": i} for d, i in zip(ch.devices, ch.device_ids)],
                        "soundIds": list(ch.sounds)})
        return {"on": split.split_enabled(col), "channels": out, "modes": list(split.MODES)}

    def _split_changed(self, change: Callable[[], Any]) -> dict[str, Any]:
        """Run one App Split change, log each sound it touched, and send the garden on once."""
        before = {s.id: dict(s.settings or {}) for s in self.col.sources}
        change()
        held = getattr(self.host, "sound_changes", None)
        for source in self.col.sources:
            old = before.get(source.id)
            if old is None or old == (source.settings or {}):
                continue
            if held is not None:
                held.append((source, old))
            else:
                sound_changed(source, old)
        self.host.commit("sound")
        return self._split_info()

    @action("audioSplit.get", "App Split (Tools › Sound › App Split): whether it's on, and each channel (Music, SFX, TTS, "
            "Voice) with on, mode (stream, me or both), streamDb, headphoneDb, its apps and its devices.")
    def audio_split_get(self, data):
        return self._split_info()

    @action("audioSplit.set", "Turn App Split on or off as a whole (no on: toggle). Off: its sounds go silent and "
            "desktop sound has their apps again; on: each comes back as it was.", on="?true or false")
    def audio_split_set(self, data):
        from sprigcast.audio import split

        on = _get(data, "on", bool, optional=True)
        on = not split.split_enabled(self.col) if on is None else on
        return self._split_changed(lambda: split.set_split_on(self.col, on))

    @action("audioSplit.toggle", "Turn App Split off if it's on, on if it's off.")
    def audio_split_toggle(self, data):
        return self.audio_split_set({})

    @action("audioSplit.setChannel", "Change one App Split channel: on or off, who hears it (stream, me or both), "
            "its stream volume (its sounds move together) and its headphone volume. Send only what changes.",
            channel="Music, SFX, TTS or Voice", on="?true or false", mode="?stream, me or both",
            streamDb="?-60 to 26", headphoneDb="?-60 to 0, on top of the stream volume")
    def audio_split_set_channel(self, data):
        from sprigcast.audio import split

        name = self._split_channel(data)
        on = _get(data, "on", bool, optional=True)
        mode = _get(data, "mode", str, optional=True)
        stream = _get(data, "streamDb", (int, float), optional=True)
        ears = _get(data, "headphoneDb", (int, float), optional=True)
        if mode is not None and mode not in split.MODES:
            raise _bad("mode must be stream, me or both.", field="mode")
        if on is None and mode is None and stream is None and ears is None:
            raise _bad("Send on, mode, streamDb or headphoneDb.")

        def change() -> None:
            if on is not None:
                split.set_on(self.col, name, on)
            if mode is not None:
                split.set_mode(self.col, name, mode)
            if ears is not None:
                split.set_headphones(self.col, name, float(ears))
            if stream is not None:
                members = [self.col.source(i) for i in next(
                    c for c in split.split_channels(self.col) if c.name == name).sounds]
                if members:  # like its slider: each sound keeps its own level beside the others
                    step = float(stream) - float(members[0].settings.get("volume_db", 0.0) or 0.0)
                    for sound in members:
                        level = round(min(26.0, max(-60.0, float(sound.settings.get("volume_db", 0.0) or 0.0)
                                                    + step)), 1)
                        sound.settings = {**sound.settings, "volume_db": level}

        return self._split_changed(change)

    @action("audioSplit.addApp", "Put an app in an App Split channel (out of any other): its sound plays there "
            "and only there. app is the program's name, e.g. Spotify.exe or Spotify.",
            channel="Music, SFX, TTS or Voice", app="the app's name")
    def audio_split_add_app(self, data):
        from sprigcast.audio import split

        name = self._split_channel(data)
        app = _get(data, "app", str).strip()
        if not app:
            raise _bad("app is missing.", field="app")
        return self._split_changed(lambda: split.add_app(self.col, name, app))

    @action("audioSplit.removeApp", "Take an app out of every App Split channel: desktop sound has it again.",
            app="the app's name")
    def audio_split_remove_app(self, data):
        from sprigcast.audio import split
        from sprigcast.sources.app_audio import plain_app

        app = _get(data, "app", str).strip()
        if not any(plain_app(app) == plain_app(a) for c in split.split_channels(self.col) for a in c.apps):
            raise _missing(f"{app!r} isn't in App Split.", "app", app)
        return self._split_changed(lambda: split.remove_app(self.col, app))

    # Leaf Record: a leaf records its own file next to the recording, with the sounds sent to it ------------------
    def _leaf_record_info(self) -> dict[str, Any]:
        from sprigcast.app import leaf_record

        leaves = [{"leafId": leaf.id, "leaf": leaf.name,
                   "sounds": [{"soundId": s.id, "sound": s.name} for s in leaf_record.sounds_in(self.col, leaf.id)]}
                  for leaf in leaf_record.recorded(self.col)]
        return {"leaves": leaves, "most": leaf_record.most(self.col.recording.encoder),
                "recording": self.host.record_status() is not None}

    @action("leafRecord.list", "The leaves that record a file of their own next to the recording (Leaf Record), "
            "with the sounds in each file, and how many can at once here (most: 3 with a graphics card's encoder, "
            "1 on the CPU).")
    def leaf_record_list(self, data):
        return self._leaf_record_info()

    @action("leafRecord.set", "Turn a leaf's own file on or off (no on: toggle). Cameras, capture cards, screens, "
            "windows, games and phones only; not while recording.", leaf="name or id", on="?true or false")
    def leaf_record_set(self, data):
        from sprigcast.app import leaf_record

        source = self._source(data, "leaf")
        if not leaf_record.can_record(source):
            raise ApiError("not_allowed", f"{source.name!r} can't record on its own.", reason="kind")
        on = _get(data, "on", bool, optional=True)
        on = not leaf_record.is_on(source) if on is None else on
        if on != leaf_record.is_on(source):
            if self.host.record_status() is not None:
                raise ApiError("busy", "Stop the recording to change this.", reason="recording")
            if on and not leaf_record.room_for_one_more(self.col):
                raise ApiError("not_allowed", f"Only {leaf_record.most(self.col.recording.encoder)} leaves can "
                               "record on their own here.", reason="full")
            leaf_record.set_on(source, on)
            self.host.commit("sources")
        return self._leaf_record_info()

    @action("leafRecord.sendSound", "Put a sound in a recorded leaf's file, or take it out (no on: toggle). With "
            "none sent, a leaf's file has its own sound (a capture card's).",
            sound="name or id", leaf="name or id", on="?true or false")
    def leaf_record_send_sound(self, data):
        from sprigcast.app import leaf_record
        from sprigcast.output.source_record import SENT

        sound = self._sound(data)
        leaf = self._source(data, "leaf")
        if not leaf_record.is_on(leaf):
            raise ApiError("not_allowed", f"{leaf.name!r} doesn't record on its own (leafRecord.set).",
                           reason="not_recorded")
        sent = leaf_record.sent_to(sound)
        on = _get(data, "on", bool, optional=True)
        on = leaf.id not in sent if on is None else on
        now = [i for i in sent if i != leaf.id] + ([leaf.id] if on else [])
        if now != sent:
            if self.host.record_status() is not None:
                raise ApiError("busy", "Stop the recording to change this.", reason="recording")
            self._set_sound(sound, {SENT: now})
        return self._leaf_record_info()

    @action("record.status", "Recording or not, for how long, the file, and whether it's paused.")
    def record_status(self, data):
        return self._status(self.host.record_status())

    @action("record.start", "Start recording. If the drive is nearly full, nothing starts: doctor_warnings says so.",
            force="?true: record anyway")
    def record_start(self, data):
        if self.host.record_status() is not None:
            raise ApiError("busy", "Already recording.", reason="already_running")
        return self._start(self.host.start_record, data, "recording")

    @action("record.stop", "Stop recording. Answers the files as they are being written (one per canvas); "
            "record.saved names them once they are closed and finished (with Save as MP4 on, the .mp4s).")
    def record_stop(self, data):
        status = self.host.record_status()
        if status is None:
            raise ApiError("not_allowed", "Not recording.")
        self.host.stop_record()
        path = status.get("path", "")
        return {"file": path, "files": list(status.get("files") or ([path] if path else []))}

    @action("record.toggle", "Start or stop recording (starting answers like record.start).",
            force="?true: record anyway")
    def record_toggle(self, data):
        if self.host.record_status() is None:
            return self.record_start(data)
        self.host.stop_record()
        return {"on": False}

    def _pause(self, pause):
        problem = getattr(self.host, "pause_record", lambda _p: "Pausing isn't available here.")(pause)
        if problem:
            raise ApiError("not_allowed", problem)
        return {"paused": bool((self.host.record_status() or {}).get("paused"))}

    @action("record.pause", "Pause the recording. The file stays open; record.resume carries on in it.")
    def record_pause(self, data):
        return self._pause(True)

    @action("record.resume", "Carry on recording in the same file after record.pause.")
    def record_resume(self, data):
        return self._pause(False)

    @action("record.toggle_pause", "Pause, or carry on after a pause.")
    def record_toggle_pause(self, data):
        return self._pause(None)

    @action("record.chapter", "Add a chapter mark to the recording at this moment (editors and players list them).",
            name="?the chapter's name (default: Chapter 1, 2...)")
    def record_chapter(self, data):
        name = data.get("name", "") if isinstance(data, dict) else ""
        problem = getattr(self.host, "mark_chapter", lambda _n="": "Chapters aren't available here.")(str(name or ""))
        if problem:
            raise ApiError("not_allowed", problem)
        return {}

    @action("stream.marker", "Mark this moment: a Twitch stream marker while live on Twitch, and a chapter in the "
            "recording while recording. where says which got it.", label="?the mark's name (default: Chapter 1, 2...)")
    def stream_marker(self, data):
        label = _get(data, "label", str, optional=True, default="")
        mark = getattr(self.host, "mark_moment", None)
        if mark is None:
            raise ApiError("not_allowed", "Marks aren't available here.")
        problem, where = mark(label or "")
        if problem:
            raise ApiError("not_allowed", "Not live on Twitch or recording." if problem == "Not recording." else problem)
        return {"ok": True, "where": where}

    @action("clips.status", "Whether clips are ready and how long a clip is.")
    def clips_status(self, data):
        rec = self.col.recording
        return {"on": self.host.clips_ready(), "seconds": rec.replay_seconds, "shapes": rec.clip_shapes,
                "tracks": list(rec.clip_tracks), "trackNames": self._clip_track_names(), "last": self.last_clip}

    def _clip_track_names(self) -> list[str]:
        """Index 0 the Clips mix, then tracks 1-5 as named in Tools → Sound → Tracks."""
        from sprigcast.core.scene import AUDIO_TRACKS

        audio = self.col.audio
        return ["Clips Mix", *(audio.track_name(i) for i in range(1, len(AUDIO_TRACKS) + 1))]

    @action("clips.set", "Keep clips ready (on) or stop (off), and how long a clip is and which sound tracks it keeps "
            "(Settings › Recording › Clips). Clips that are ready start again with the new length or tracks.",
            on="?true or false", seconds="?5 to 600", tracks="?0 (the Clips mix) and tracks 1-5 to keep, e.g. [1, 3]")
    def clips_set(self, data):
        from sprigcast.core.scene import AUDIO_TRACKS

        on = _get(data, "on", bool, optional=True)
        seconds = _get(data, "seconds", int, optional=True)
        tracks = _get(data, "tracks", list, optional=True)
        if seconds is not None and not 5 <= seconds <= 600:
            raise _bad("seconds must be 5 to 600.", field="seconds", reason="out_of_range")
        if tracks is not None:
            if not tracks or not all(isinstance(t, int) and not isinstance(t, bool) and 0 <= t <= len(AUDIO_TRACKS)
                                     for t in tracks):
                raise _bad(f"tracks must be one or more of 0 to {len(AUDIO_TRACKS)}.", field="tracks")
            tracks = sorted(set(tracks))
        if on is None and seconds is None and tracks is None:
            raise _bad("Send on, seconds or tracks.", field="on", reason="missing")
        if seconds is not None or tracks is not None:
            rec = self.col.recording
            change = getattr(self.host, "set_clip_settings", None)
            if change is not None:
                change(seconds, tracks)
            else:
                rec.replay_seconds = rec.replay_seconds if seconds is None else seconds
                rec.clip_tracks = rec.clip_tracks if tracks is None else tracks
        if on is not None and on != self.host.clips_ready():
            problem = self.host.set_clips(on)
            if problem:
                raise ApiError("not_allowed", problem)
        out = self.clips_status({})
        if on is not None:
            # The window turns clips on or off a moment later, so clips_ready() still says the old state here: the
            # answer is what was asked, as camera.set's is (Dew, build 11: off was answered on: true). clips.changed
            # follows.
            out["on"] = on
        return out

    @action("camera.status", "Whether SprigCast Camera (the virtual camera) is on.")
    def camera_status(self, data):
        return {"on": bool(getattr(self.host, "camera_on", lambda: False)())}

    @action("camera.set", "Turn SprigCast Camera on or off (no on: toggle).", on="?true or false")
    def camera_set(self, data):
        current = bool(getattr(self.host, "camera_on", lambda: False)())
        on = _get(data, "on", bool, optional=True)
        on = (not current) if on is None else on
        if on != current:
            problem = self.host.set_camera(on)
            if problem:
                raise ApiError("not_allowed", problem)
        return {"on": on}

    @action("camera.toggle", "Turn SprigCast Camera on if it's off, off if it's on.")
    def camera_toggle(self, data):
        return self.camera_set({})

    @action("clip.save", "Save the last seconds as a clip (gets clips ready first if they're off). Answers with "
                         "the file names at once; the clip.saved event says when they are written. clip is true "
                         "when a clip is being saved; when it is false, note says why and when one can be.")
    def clip_save(self, data):
        if not self.host.clips_ready():
            problem = self.host.set_clips(True)
            if problem:
                raise ApiError("not_allowed", problem)
            return {"saved": [], "started": True, "clip": False,
                    "note": "No clip was saved: clips were off and are starting now. Ask again once clips.changed "
                            "says they are on; a clip holds only what happened after that."}
        self.last_clip = self.host.save_clip()
        if not self.last_clip:
            return {"saved": [], "started": False, "clip": False,
                    "note": "No clip was saved: SprigCast couldn't save it. Its log says why."}
        return {"saved": self.last_clip, "started": False, "clip": True}

    # Media (video and sound files) ---------------------------------------------------------------

    def _media(self, data: dict[str, Any]) -> SourceConfig:
        source = self._source(data, "media")
        if source.kind != "media":
            raise ApiError("not_allowed", f"{source.name!r} isn't a video or sound file.")
        return source

    def _media_info(self, source: SourceConfig, info: dict[str, Any] | None = None) -> dict[str, Any]:
        info = info if info is not None else self.host.media_info(source.id)
        out = {"media": source.name, "id": source.id, "file": str(source.settings.get("path", "")),
               "loop": bool(source.settings.get("loop"))}
        if info:
            out.update({k: info[k] for k in ("state", "position", "duration", "video", "track", "tracks") if k in info})
        else:
            out["state"] = "unloaded"  # its bloom hasn't been on screen yet
        from sprigcast import playlist

        if playlist.is_playlist(source.settings):  # (user 2026-12-19) a sound file with a playlist
            out["playlist"] = playlist.tracks(source.settings)
            out["shuffle"] = bool(source.settings.get("shuffle"))
            out["loopList"] = playlist.loops(source.settings)
            out["crossfade"] = playlist.crossfade_seconds(source.settings)
        if getattr(getattr(self, "caller", None), "anywhere", False):  # a phone away from home: names, never the
            import os  # PC's folders (Cedar, 2027-01-01)

            out["file"] = os.path.basename(out["file"])
            if "playlist" in out:
                out["playlist"] = [os.path.basename(str(t)) for t in out["playlist"]]
        from sprigcast.sources import media as media_files

        if media_files.is_sound_file(str(source.settings.get("path", ""))):  # how a sound file plays (Sound)
            out.update({"plays": media_files.plays_mode(source.settings),
                        "backOnAir": "restart" if source.settings.get("restart_on_show", True) else "resume",
                        "fadeIn": media_files.fade_seconds(source.settings, "in"),
                        "fadeOut": media_files.fade_seconds(source.settings, "out")})
        return out

    def _media_do(self, data: dict[str, Any], what: str, seconds: float | None = None) -> dict[str, Any]:
        source = self._media(data)
        info = self.host.media_control(source.id, what, seconds)
        if info is None:
            raise ApiError("not_allowed", f"{source.name!r} isn't loaded yet: put its bloom on screen first.")
        return self._media_info(source, info)

    @action("media.list", "Every video and sound file, with what it's doing (playing, paused, stopped, ended).")
    def media_list(self, data):
        return {"media": [self._media_info(s) for s in self.col.sources if s.kind == "media"]}

    @action("media.status", "What a video or sound file is doing, where it is and how long it is.", media="name or id")
    def media_status(self, data):
        return self._media_info(self._media(data))

    @action("media.play", "Play (from the start if it ended or was stopped).", media="name or id")
    def media_play(self, data):
        return self._media_do(data, "play")

    @action("media.pause", "Pause where it is.", media="name or id")
    def media_pause(self, data):
        return self._media_do(data, "pause")

    @action("media.toggle", "Pause if playing, else play.", media="name or id")
    def media_toggle(self, data):
        return self._media_do(data, "toggle")

    @action("media.restart", "Play from the start.", media="name or id")
    def media_restart(self, data):
        return self._media_do(data, "restart")

    @action("media.stop", "Stop and show nothing (play starts from the beginning).", media="name or id")
    def media_stop(self, data):
        return self._media_do(data, "stop")

    @action("media.next", "A playlist's next file (a single file: nothing).", media="name or id")
    def media_next(self, data):
        return self._media_do(data, "next")

    @action("media.previous", "A playlist's file before, or this one from the start when it's a few seconds in.",
            media="name or id")
    def media_previous(self, data):
        return self._media_do(data, "previous")

    @action("media.shuffle", "Play a playlist in a mixed order or as listed (no on: toggle).", media="name or id",
            on="?true or false")
    def media_shuffle(self, data):
        source = self._media(data)
        on = _get(data, "on", bool, optional=True)
        source.settings = {**source.settings, "shuffle": (not source.settings.get("shuffle")) if on is None else on}
        self.host.commit("sources")
        return self._media_info(source)

    @action("media.set", "Change how a sound file plays, as its settings window does: only the fields sent change.",
            media="name or id", plays="?bloom (while a bloom it's in is on air), hand (Play or its key) or open "
            "(from when SprigCast opens)", backOnAir="?restart or resume", fadeIn="?seconds (0 to 10)",
            fadeOut="?seconds (0 to 10)", crossfade="?a playlist's crossfade, seconds (0 to 12, 0 off)",
            loopList="?a playlist starts over after its last file")
    def media_set(self, data):
        from sprigcast import playlist
        from sprigcast.sources import media as media_files

        source = self._media(data)
        if not media_files.is_sound_file(str(source.settings.get("path", ""))):
            raise ApiError("bad_request", f"{source.name!r} is a video: only sound files have these settings.")
        change: dict[str, Any] = {}
        plays = _get(data, "plays", str, optional=True)
        if plays is not None:
            if plays not in media_files.PLAYS:
                raise _bad("plays must be bloom, hand or open.")
            change.update({"plays": plays, "play_on_start": plays == "open"})
        back = _get(data, "backOnAir", str, optional=True)
        if back is not None:
            if back not in ("restart", "resume"):
                raise _bad("backOnAir must be restart or resume.")
            change["restart_on_show"] = back == "restart"
        for field, key, most in (("fadeIn", "fade_in_s", media_files.FADE_MAX_S),
                                 ("fadeOut", "fade_out_s", media_files.FADE_MAX_S),
                                 ("crossfade", "crossfade_s", playlist.CROSSFADE_MAX_S)):
            value = _get(data, field, float, optional=True)
            if value is not None:
                change[key] = round(min(max(value, 0.0), most), 1)
        loop_list = _get(data, "loopList", bool, optional=True)
        if loop_list is not None:
            change["loop_list"] = loop_list
        if ("crossfade_s" in change or "loop_list" in change) and not playlist.is_playlist(source.settings):
            raise ApiError("bad_request", f"{source.name!r} has no playlist: crossfade and loopList need one.")
        if change:
            source.settings = {**source.settings, **change}
            self.host.commit("sources")
        return self._media_info(source)

    @action("media.seek", "Jump to a time.", media="name or id", seconds="?time from the start",
            change="?seconds to move (negative: back)")
    def media_seek(self, data):
        source = self._media(data)
        seconds = _get(data, "seconds", float, optional=True)
        change = _get(data, "change", float, optional=True)
        if (seconds is None) == (change is None):
            raise _bad("Give seconds or change.")
        if change is not None:
            current = self.host.media_info(source.id)
            if current is None:
                raise ApiError("not_allowed", f"{source.name!r} isn't loaded yet: put its bloom on screen first.")
            seconds = current["position"] + change
        return self._media_do(data, "seek", max(0.0, seconds))

    @action("media.loop", "Loop it or not (no on: toggle).", media="name or id", on="?true or false")
    def media_loop(self, data):
        source = self._media(data)
        on = _get(data, "on", bool, optional=True)
        source.settings = {**source.settings, "loop": (not source.settings.get("loop")) if on is None else on}
        self.host.commit("sources")
        return self._media_info(source)

    @action("media.toggleLoop", "Loop it if it doesn't, stop looping if it does.", media="name or id")
    def media_toggle_loop(self, data):
        return self.media_loop({k: v for k, v in data.items() if k != "on"})

    # Screenshots ---------------------------------------------------------------------------------

    @action("screenshot.take", "A picture of what's on air in each shape, or of one source or bloom.",
            shape="?both (default), horizontal or vertical",
            source="?just this source (a camera...), name or id", bloom="?just this bloom, name or id",
            width="?shrink to this width in pixels (keeps the shape)",
            save="?true (default): save PNGs in the recordings folder, under Screenshots",
            data="?true: send the picture back as base64 PNG (for bots and pages; large)")
    def screenshot_take(self, data):
        shape = self._shape(data)
        width = _get(data, "width", int, optional=True)
        if width is not None and not 16 <= width <= 7680:
            raise _bad("width must be between 16 and 7680.")
        save = _get(data, "save", bool, optional=True, default=True)
        as_data = _get(data, "data", bool, optional=True, default=False)
        if not save and not as_data:
            raise _bad("Nothing to do: give save or data.")
        if data.get("source") is not None or data.get("bloom") is not None:
            return self._one_shot(data, shape, width, save, as_data)
        shapes = self._shapes() if shape == "both" else [shape]
        return self._canvas_shots(shapes, width, save, as_data, lambda shots: {"shots": self._on_air_named(shots)})

    def _on_air_named(self, shots: list[dict], name: str | None = None) -> list[dict]:
        """Each canvas picture with the bloom on air there: `bloom` (its name; `name` when the bloom was asked
        for by one) and `bloomId`, null when nothing is on air on that canvas."""
        out = []
        for shot in shots:
            scene = self.col.active_scene(shot.get("shape", ""))
            out.append({**shot, "bloom": name if name is not None else (scene.name if scene is not None else None),
                        "bloomId": scene.id if scene is not None else None})
        return out

    def _canvas_shots(self, shapes, width, save, as_data, done):
        """Pictures of what's on air in these shapes: done(shots), now or Later."""
        def checked(shots):
            if not shots:
                raise ApiError("not_allowed", "Nothing is drawing right now, so there's nothing to picture.")
            return done(shots)

        later = self._later("screenshot_later")
        if later is not None:
            return _saving(later(shapes, width, save, as_data)).map(checked)
        try:
            shots = self.host.screenshot(shapes, width, save, as_data)
        except OSError as exc:
            raise ApiError("failed", f"Couldn't save the screenshot: {exc}") from exc
        return checked(shots)

    def _one_shot(self, data, shape: str, width: int | None, save: bool, as_data: bool):
        """screenshot.take of one source or bloom. A bloom on air is pictured as its canvas; one off air, as
        its sprig drawn on its own."""
        if data.get("source") is not None:
            source = self._source(data, "source")
            target, name = source.id, source.name
        else:
            bloom = self._bloom(data)
            family = self.col.linked_with(bloom.id)
            if data.get("shape") is None:
                # No shape given and the bloom named is one canvas's own (its id, or a name only it has): that
                # canvas. {"bloom": "bloom-8"}, the vertical Gameplay, answered with the horizontal one first
                # (PC, 2026-11-21). The main bloom, or a name its shapes share, is still every shape.
                wanted = data["bloom"]
                named = next((s for s in family if s.id == wanted), None) or \
                    next((s for s in family if s.name == wanted), None)
                if named is not None and named is not bloom:
                    shape = named.canvas
            # A shape this bloom has no layout for is said, not quietly left out: a bloom made for one canvas (its
            # vertical look being another bloom) answered "both" with one picture and no word why (PC, 2026-11-21).
            asked = self._shapes() if shape == "both" else [shape]
            skipped = [{"shape": c, "why": f"{bloom.name!r} has no {c} layout."}
                       for c in asked if all(s.canvas != c for s in family)]
            if shape != "both":
                family = [s for s in family if s.canvas == shape] or family
            def noted(out):
                return {**out, "skipped": skipped} if skipped else out

            on_air = [s.canvas for s in family if self.col.active_scenes.get(s.canvas) == s.id]
            if on_air and shape == "both":
                skipped += [{"shape": s.canvas, "why": f"{bloom.name!r} isn't on air there."}
                            for s in family if s.canvas not in on_air]
            if on_air:  # each shape it's on air in ("both" gave only the first)
                return self._canvas_shots(on_air if shape == "both" else on_air[:1], width, save, as_data,
                                          lambda shots: noted({"shots": self._on_air_named(shots, bloom.name)}))
            off_air = getattr(self.host, "bloom_screenshot", None)
            if off_air is not None:  # drawn on its own canvas, nothing on air changes; its sources wake for it
                if self.host.stream_status() is not None or self.host.record_status() is not None:
                    raise ApiError("not_allowed", f"{bloom.name!r} isn't on air. A bloom off air can't be pictured "
                                                  "while live or recording: its sources would have to wake.")
                layouts = family if shape == "both" else family[:1]
                later = self._later("bloom_screenshots_later")
                if later is not None:  # every shape at once, on a worker
                    def collected(got, layouts=layouts, name=bloom.name):
                        shots = [{"shape": layout.canvas, **shot, "bloom": name, "bloomId": layout.id, "on_air": False}
                                 for layout, shot in zip(layouts, got) if shot is not None]
                        if not shots:
                            raise ApiError("not_allowed", "Nothing is drawing right now, so there's nothing to picture.")
                        return noted({"shots": shots})

                    return _saving(later([layout.id for layout in layouts], bloom.name, width, save,
                                         as_data)).map(collected)
                shots = []
                for layout in layouts:
                    try:
                        shot = off_air(layout.id, bloom.name, width, save, as_data)
                    except OSError as exc:
                        raise ApiError("failed", f"Couldn't save the screenshot: {exc}") from exc
                    if shot is not None:
                        shots.append({"shape": layout.canvas, **shot, "bloom": bloom.name, "bloomId": layout.id,
                                      "on_air": False})
                if not shots:
                    raise ApiError("not_allowed", "Nothing is drawing right now, so there's nothing to picture.")
                return noted({"shots": shots})
            placed = [i.source for i in family[0].items]
            if len(placed) != 1:
                raise ApiError("not_allowed", f"{bloom.name!r} isn't on air, so there's nothing to picture.")
            target, name = placed[0], bloom.name
        shoot = getattr(self.host, "source_screenshot", None)
        if shoot is None:
            raise ApiError("not_allowed", "Pictures of one source aren't possible here.")
        key = "source" if data.get("source") is not None else "bloom"

        def checked(shot):
            if shot is None:
                raise ApiError("not_allowed", f"{name!r} isn't drawing right now, so there's nothing to picture.")
            return {"shots": [{**shot, key: name}]}

        later = self._later("source_screenshot_later")
        if later is not None:
            return _saving(later(target, name, width, save, as_data)).map(checked)
        try:
            shot = shoot(target, name, width, save, as_data)
        except OSError as exc:
            raise ApiError("failed", f"Couldn't save the screenshot: {exc}") from exc
        return checked(shot)

    # Transitions ---------------------------------------------------------------------------------

    @action("transition.set", "Change the usual transition, its length and (Move) how it moves.",
            kind="?" + ", ".join(TRANSITION_KINDS), ms="?length in milliseconds, 50 to 20000",
            easing="?Move only: " + ", ".join(MOVE_EASINGS),
            unmatched="?Move only, what only one bloom shows: " + ", ".join(MOVE_UNMATCHED))
    def transition_set(self, data):
        kind = _get(data, "kind", str, optional=True)
        ms = _get(data, "ms", float, optional=True)
        easing = _get(data, "easing", str, optional=True)
        unmatched = _get(data, "unmatched", str, optional=True)
        if kind is None and ms is None and easing is None and unmatched is None:
            raise _bad("Give kind, ms, easing or unmatched.")
        if kind is not None and kind not in TRANSITION_KINDS:
            raise _bad(f"kind must be one of {', '.join(TRANSITION_KINDS)}.")
        if ms is not None and not 50 <= ms <= 20000:
            raise _bad("ms must be 50 to 20000.")
        if easing is not None and easing not in MOVE_EASINGS:
            raise _bad(f"easing must be one of {', '.join(MOVE_EASINGS)}.")
        if unmatched is not None and unmatched not in MOVE_UNMATCHED:
            raise _bad(f"unmatched must be one of {', '.join(MOVE_UNMATCHED)}.")
        t = self.col.transition
        if kind is not None:
            t.kind = kind  # type: ignore[assignment]
        if ms is not None:
            t.duration_ms = int(ms)
        if easing is not None:
            t.easing = easing  # type: ignore[assignment]
        if unmatched is not None:
            t.unmatched = unmatched  # type: ignore[assignment]
        self.host.commit("transition")
        return self._transition_info()

    def _transition_info(self) -> dict[str, Any]:
        t = self.col.transition
        return {"kind": t.kind, "ms": t.duration_ms, "easing": t.easing, "unmatched": t.unmatched}

    @action("transition.get", "The usual transition, its length and (Move) how it moves.")
    def transition_get(self, data):
        return {**self._transition_info(), "kinds": list(TRANSITION_KINDS), "easings": list(MOVE_EASINGS),
                "unmatched_choices": list(MOVE_UNMATCHED)}

    # Events ---------------------------------------------------------------------------------------

    def snapshot(self, full: bool = True) -> dict[str, Any]:
        """full=False: the settings and filters are taken from the last look instead of written out again (the
        half-second watch, when nothing was edited or asked: writing every source's settings out as JSON held
        Python's lock 13 ms at a time and slowed the frames, PC heavy run 2026-11-17)."""
        col = self.col
        last = getattr(self, "_last", None)
        if not full and last is not None:
            here = {src.id for src in col.sources}  # a source gone since: never named from the old look
            filters = {key: v for key, v in last["filters"].items() if key[0] in here}
            settings = {sid: v for sid, v in last["settings"].items() if sid in here}
        else:
            seen, self._written = getattr(self, "_written", {}), {}
            filters = {(s.id, f.id): (f.enabled, self._as_text(seen, (s.id, f.id), f.settings))
                       for s in col.sources for f in s.filters}
            settings = {s.id: self._as_text(seen, s.id, s.settings) for s in col.sources}
        items = {}
        for scene in col.scenes:
            for i, item in enumerate(scene.items):
                items[(scene.id, i, item.source)] = item.visible
        if not full and last is not None and "places" in last:
            places = last["places"]  # a move ends with a full look (an edit), so the watch needn't write these out
        else:
            places = {(scene.id, i.source): (i.x, i.y, i.scale, i.sy, i.rotation, i.crop, i.bounds, i.bounds_size,
                                             i.bounds_align, i.align)
                      for scene in col.scenes for i in scene.items}
        return {
            "onAir": dict(col.active_scenes),
            "blooms": [(b.id, b.name) for b in self._blooms()],
            "items": items,
            "places": places,
            "ducking": bool(col.audio.ducking),
            "sounds": {s.id: (bool(s.settings.get("muted", False)), float(s.settings.get("volume_db", 0.0)),
                              float(s.settings.get("balance", 0.0) or 0.0), monitor_word(s.settings.get("monitor")),
                              _vod_safe(s))
                       for s in col.sources if self._has_sound(s)},
            "filters": filters,
            "settings": settings,
            "sourceList": {s.id: (s.name, s.kind) for s in col.sources if s.kind != PART_KIND},
            "layouts": {scene.id: tuple(i.source for i in scene.items) for scene in col.scenes},
            "plugins": self._plugin_ids(),
            "stream": self.host.stream_status() is not None,
            "streamKey": getattr(self.host, "stream_key", lambda: 0)(),
            "record": self.host.record_status() is not None,
            "recordPaused": bool((self.host.record_status() or {}).get("paused")),
            "clips": self.host.clips_ready(),
            "placeStates": {pid: (place_state(now), int(now.get("reconnects", 0)))
                            for pid, now in (getattr(self.host, "stream_places", dict)() or {}).items()},
            "camera": bool(getattr(self.host, "camera_on", lambda: False)()),
            "transition": (col.transition.kind, col.transition.duration_ms),
            "states": {p.id: p.state for p in col.parts()},
            "media": {s.id: self._media_state(s.id) for s in col.sources if s.kind == "media"},
            "shelf": self._shelf(),
        }

    def _as_text(self, seen: dict, key: Any, settings: dict[str, Any]) -> str:
        """These settings as JSON text, written out only when they differ from the last look: comparing two
        dicts is many times quicker than writing one out, and nearly all of them are the same from one look to
        the next (writing every source's out held the window 603 ms on the PC mid-stream with Settings open,
        and a frame came 125 ms late, 2026-11-21). The copy kept is this look's own: an edit in place still shows."""
        kept = seen.get(key)
        if kept is None or kept[0] != settings:
            kept = (copy.deepcopy(settings), json.dumps(settings, sort_keys=True, default=str))
        self._written[key] = kept
        return kept[1]

    def _media_state(self, source_id: str) -> str | None:
        recent = getattr(self.host, "media_state", None)
        if recent is not None:
            return recent(source_id)
        return (self.host.media_info(source_id) or {}).get("state")

    @staticmethod
    def _plugin_ids() -> tuple[str, ...]:
        """The plugins that are added now (their actions are registered), for plugins.changed. Each module looked
        at once, not once per action (67 ms on the PC with every built-in's actions)."""
        import sys

        ids = set()
        for module in {extra.module for extra in _PLUGIN_ACTIONS.values()}:
            if module.startswith("sprigcast_plugin_") and module not in sys.modules:
                continue
            head = getattr(sys.modules.get(module), "PLUGIN", None) or {}
            ids.add(str(head.get("id") or module.removeprefix("sprigcast_plugin_")))
        return tuple(sorted(ids))

    def _blooms_showing(self, part: Scene) -> list[str]:
        """The blooms whose own sprig this is (blooms hold sprigs only), so an item.changed inside it can say."""
        out = []
        for bloom in self._blooms():
            sprig = self.col.bloom_sprig(bloom)
            if sprig is not None and sprig.id == part.id:
                out.append(bloom.name)
        return out

    def changes(self, full: bool = True) -> list[tuple[str, dict[str, Any]]]:
        """(event name, data) for what changed since the last call. full=False: see snapshot."""
        now = self.snapshot(full)
        last, self._last = self._last, now
        if last is None:
            return []
        out: list[tuple[str, dict[str, Any]]] = []
        scenes = {s.id: s for s in self.col.scenes}
        sources = {s.id: s for s in self.col.sources}
        families = self._families()

        def bloom_ref(scene_id: str) -> dict[str, Any]:
            scene = scenes.get(scene_id)
            main = self._main_shape(scene, families) if scene is not None and scene.kind == "show" else scene
            return {"bloom": main.name if main else scene_id, "bloomId": main.id if main else scene_id}

        shelf, old = now["shelf"], last["shelf"]
        for kind in ("garden", "path"):
            if shelf[kind + "s"] != old[kind + "s"]:
                out.append((f"{kind}s.changed", {kind + "s": shelf[kind + "s"]}))
            if shelf[kind] != old[kind]:
                out.append((f"{kind}.changed", {kind: shelf[kind]}))
        if now["blooms"] != last["blooms"]:
            out.append(("blooms.changed", {"blooms": [{"id": i, "name": n} for i, n in now["blooms"]]}))
        for shape, scene_id in now["onAir"].items():
            if last["onAir"].get(shape) != scene_id:
                out.append(("bloom.shown", {**bloom_ref(scene_id), "shape": shape}))
        owners: dict[str, list[str]] = {}
        for key, visible in now["items"].items():
            if key in last["items"] and last["items"][key] != visible:
                scene = scenes.get(key[0])
                if scene is not None and scene.kind == "part":
                    part = self.col.main_part(scene)
                    where = {"sprig": part.name, "blooms": owners.setdefault(part.id, self._blooms_showing(part))}
                else:
                    where = bloom_ref(key[0])
                out.append(("item.changed", {**where, "shape": scene.canvas if scene else None,
                                             "item": self._item_name(key[2]), "itemId": self._item_key(key[2]),
                                             "visible": visible}))
        if now["places"] is not last.get("places"):
            for key, place in now["places"].items():
                before = last.get("places", {}).get(key)
                scene = scenes.get(key[0])
                if before is None or before == place or scene is None:
                    continue
                if scene.kind == "part":
                    part = self.col.main_part(scene)
                    where = {"sprig": part.name, "blooms": owners.setdefault(part.id, self._blooms_showing(part))}
                else:
                    where = bloom_ref(key[0])
                x, y, sx, sy, rotation, crop, bounds, bounds_size, bounds_align, align = place
                out.append(("item.moved", {
                    **where, "shape": scene.canvas, "item": self._item_name(key[1]), "itemId": self._item_key(key[1]),
                    "x": x, "y": y, "scale_x": sx, "scale_y": sy, "rotation": rotation, "align": align,
                    "crop": dict(zip(("left", "top", "right", "bottom"), crop)),
                    "bounds": {"mode": bounds, "width": bounds_size[0], "height": bounds_size[1],
                               "align": bounds_align}}))
        if "ducking" in last and last["ducking"] != now["ducking"]:
            out.append(("sound.ducking", {"on": now["ducking"]}))
        for sid, sound in now["sounds"].items():
            old = last["sounds"].get(sid)
            if old is not None and old != sound:
                out.append(("sound.changed", self._sound_info(sources[sid])))
        for (sid, fid), state in now["filters"].items():
            old = last["filters"].get((sid, fid))
            if old != state:
                found = next((f for f in sources[sid].filters if f.id == fid), None)
                if found is not None:
                    out.append(("filter.changed", {"source": sources[sid].name, "sourceId": sid,
                                                   "added": old is None, **self._filter_info(found)}))
        for (sid, fid) in set(last["filters"]) - set(now["filters"]):
            name = sources[sid].name if sid in sources else sid
            out.append(("filter.removed", {"source": name, "sourceId": sid, "id": fid}))
        out += self._effects_ended(last["filters"], now["filters"], sources)
        for sid, settings in now["settings"].items():
            if sid in last["settings"] and last["settings"][sid] != settings and sources[sid].kind != PART_KIND:
                out.append(("source.changed", {"source": sources[sid].name, "sourceId": sid,
                                               "settings": dict(sources[sid].settings)}))
        if "sourceList" in last and now["sourceList"] != last["sourceList"]:
            out.append(("sources.changed", {
                "sources": [{"id": sid, "name": n, "kind": k} for sid, (n, k) in now["sourceList"].items()],
                "added": [n for sid, (n, _) in now["sourceList"].items() if sid not in last["sourceList"]],
                "removed": [n for sid, (n, _) in last["sourceList"].items() if sid not in now["sourceList"]],
                "renamed": [{"from": last["sourceList"][sid][0], "to": n} for sid, (n, _) in now["sourceList"].items()
                            if sid in last["sourceList"] and last["sourceList"][sid][0] != n]}))
        for scene_id, held in now.get("layouts", {}).items():
            if "layouts" not in last:
                break
            before = last["layouts"].get(scene_id, ())  # a new bloom or sprig counts from empty
            scene = scenes.get(scene_id)
            if before == held or scene is None:
                continue
            if scene.kind == "part":
                part = self.col.main_part(scene)
                where = {"sprig": part.name, "blooms": owners.setdefault(part.id, self._blooms_showing(part))}
            else:
                where = bloom_ref(scene_id)
            out.append(("items.changed", {**where, "shape": scene.canvas,
                                          "items": [{"item": self._item_name(sid), "itemId": self._item_key(sid)}
                                                    for sid in reversed(held)]}))  # top first, as items.list
        if "plugins" in last and now["plugins"] != last["plugins"]:
            out.append(("plugins.changed", {"plugins": list(now["plugins"]),
                                            "added": sorted(set(now["plugins"]) - set(last["plugins"])),
                                            "removed": sorted(set(last["plugins"]) - set(now["plugins"]))}))
        if now["stream"] and last.get("stream") and now.get("streamKey") != last.get("streamKey"):
            out.append(("stream.changed", {"on": False}))  # ended and started again between two looks: both said
            out.append(("stream.changed", {"on": True}))
        for key, name in (("stream", "stream.changed"), ("record", "record.changed"), ("clips", "clips.changed"),
                          ("camera", "camera.changed")):
            if now.get(key) != last.get(key):
                out.append((name, {"on": now[key]}))
        out += self._place_events(last.get("placeStates"), now["placeStates"])
        if "recordPaused" in last and now["recordPaused"] != last["recordPaused"] and now["record"]:
            out.append(("record.paused", {"paused": now["recordPaused"]}))
        if now["transition"] != last["transition"]:
            out.append(("transition.changed", {"kind": now["transition"][0], "ms": now["transition"][1]}))
        for pid, state in now["states"].items():
            if pid in last["states"] and last["states"][pid] != state:
                out.append(("sprig.state", {"sprig": scenes[pid].name, "sprigId": pid, "state": state}))
        for sid, state in now["media"].items():
            if sid in last["media"] and last["media"][sid] != state and state is not None:
                out.append(("media.changed", self._media_info(sources[sid])))
        return out

    def _place_events(self, last: dict | None, now: dict) -> list[tuple[str, dict[str, Any]]]:
        """place.changed: one place started, dropped, is trying again (each try says so) or came back, or stopped."""
        if last is None:
            return []
        out = []
        names = place_names(self.col)
        outputs = {o.id: o for o in self.col.outputs}
        for pid in [*now, *(p for p in last if p not in now)]:
            state, tries = now.get(pid, ("stopped", last.get(pid, ("", 0))[1]))
            was, was_tries = last.get(pid, ("stopped", 0))
            if (state, tries) == (was, was_tries):
                continue
            o = outputs.get(pid)
            out.append(("place.changed", {
                "place": pid, "name": names.get(pid, pid), "service": o.service if o else None,
                "shape": o.canvas if o else None, "state": state, "was": was, "reconnects": tries,
                "dropped": tries > was_tries and "live" in (was, state)}))  # it lost its connection (also between looks)
        return out

    EFFECTS = {"pixelate": "hide.pixelate", "blackout": "hide.blackout", "barrel_roll": "roll.spin",
               "freeze": "freeze.start"}

    def _effects_ended(self, last: dict, now: dict, sources: dict) -> list[tuple[str, dict[str, Any]]]:
        """effect.ended: a Hide it, Barrel Roll or Freeze effect finished (its time was up, or hide.show), or was replaced
        (pixelate swapped for blackout, a new spin started over a running one)."""
        out = []
        turned_on = {sid for (sid, fid), (on, _) in now.items() if on and not (last.get((sid, fid)) or (False,))[0]}
        for (sid, fid), (was_on, was_settings) in last.items():
            if not was_on or sid not in sources:
                continue
            flt = next((f for f in sources[sid].filters if f.id == fid), None)
            kind = flt.kind if flt is not None else None
            if kind not in self.EFFECTS:
                continue
            on, settings = now.get((sid, fid), (False, was_settings))
            restarted = on and kind == "barrel_roll" and \
                json.loads(settings).get("run") != json.loads(was_settings).get("run")
            if on and not restarted:
                continue
            out.append(("effect.ended", {"source": sources[sid].name, "sourceId": sid, "effect": self.EFFECTS[kind],
                                         "reason": "replaced" if restarted or sid in turned_on else "ended"}))
        return out

    def meters(self, levels: dict[str, tuple[float, float]]) -> dict[str, Any]:
        return {"levels": {sid: {"peakDb": round(p, 1), "rmsDb": round(r, 1)} for sid, (p, r) in levels.items()}}


def event_group(name: str) -> str:
    """bloom.shown -> bloom; stream.changed -> output; meters -> meters."""
    head = name.split(".", 1)[0]
    if name in _PLUGIN_EVENT_GROUPS:
        return _PLUGIN_EVENT_GROUPS[name]
    if name in _PLUGIN_EVENT_NAMES:
        return "plugin"
    own = _OWN_EVENT_HEADS.get(head)
    if own is not None:  # Break & End Guard's stream.limit must not take stream.changed into "plugin" with it
        return own
    if head in _PLUGIN_EVENTS:
        return "plugin"
    return head


_OWN_EVENT_HEADS = {
    **{g: g for g in EVENT_GROUPS}, **{g: g for g in HIGH_VOLUME},
    **{"blooms": "bloom", "stream": "output", "record": "output", "clips": "output",
            "places": "output", "place": "output", "camera": "output", "items": "item", "gardens": "garden", "paths": "path",
            "sources": "source", "plugins": "plugin", "effect": "filter", "optimize": "output", "update": "output"}}


# Actions that only look: answering one changes nothing, so it needn't start a full look for events
# (control_server soon). An app reconnecting 23 times a minute to ask record.status started a full look
# (every source's settings written out as JSON) each time (PC native run, 2026-11-17).
LOOKING_SUFFIXES = (".list", ".get", ".status", ".info", ".actions", ".stats", ".current", ".kinds", ".protocol")
LOOKING = frozenset({"crittercatch.keepers", "crittercatch.keeper", "crittercatch.critter", "crittercatch.guide",
                     "crittercatch.shop", "crittercatch.picture"})  # the phone asks for a picture of each of the 151 the first time


def actions_in(message: Any) -> list[str]:
    """The actions in one message (a step list's, in order), for the control log."""
    if not isinstance(message, dict):
        return []
    if isinstance(message.get("steps"), list):
        return [str(step["do"]) for step in message["steps"] if isinstance(step, dict) and "do" in step]
    return [str(message["do"])] if "do" in message else []


def may_change(message: Any) -> bool:
    """Whether running this message could change anything (a welcome, an events choice or only looking can't)."""
    if not isinstance(message, dict):
        return False
    if "steps" in message:
        steps = message["steps"] if isinstance(message["steps"], list) else []
        return any(may_change(step) for step in steps if isinstance(step, dict) and "do" in step)
    name = message.get("do")
    if name is None:
        return False
    return not (isinstance(name, str) and (name.endswith(LOOKING_SUFFIXES) or name in LOOKING))


@dataclass
class NativeSession:
    """One app on the SprigCast API. receive() yields texts to send or a Close."""

    api: NativeApi
    password: str = ""
    keys: list[str] = field(default_factory=list)  # paired devices' keys: each works like the password
    pairing: Any = None  # control.pairing.Pairing: a code from Settings → Connections → Pair a device
    key: str = ""  # the paired key it signed in with (removing that device closes this connection)
    name: str = ""  # what it calls itself in its greeting ("name"): only ever for the log
    welcomed: bool = False
    events: set[str] = field(default_factory=lambda: set(EVENT_GROUPS))
    event_names: set[str] = field(default_factory=set)  # single events asked for by name ("place.changed")
    unknown_events: list[str] = field(default_factory=list)  # what the last events choice named that isn't one
    salt: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    challenge: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    may_change: bool = True  # whether the last message received could have changed something (may_change)
    asked: list[str] = field(default_factory=list)  # the actions in the last message (the control log)
    api_version: int = 0  # what the app asked for in its first message ("api"); 0 when it didn't say

    def hello(self) -> str:
        hello: dict[str, Any] = {"app": "SprigCast", "version": __version__, "api": API_VERSION, "apis": list(APIS),
                                 "preview": PREVIEW,
                                 "auth": {"salt": self.salt, "challenge": self.challenge} if self.password else None}
        return json.dumps({"hello": hello})

    def wants(self, group: str) -> bool:
        return self.welcomed and group in self.events

    def event(self, name: str, data: dict[str, Any]) -> str | None:
        if name == ALWAYS_SENT and self.welcomed:
            pass  # every app hears that SprigCast is closing, whatever groups it asked for
        elif not (self.wants(event_group(name)) or (self.welcomed and name in self.event_names)):
            return None
        if self.api_version >= 1:
            from datetime import datetime, timezone

            at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            group = None if name == ALWAYS_SENT else event_group(name)
            return json.dumps({"event": name, "group": group, "data": camel_out(data), "at": at}, default=str)
        return json.dumps({"event": name, **data}, default=str)

    def _set_events(self, wanted: Any) -> None:
        """"all", "none", or a list of groups ("bloom"), high-volume groups ("meters") and single events by name
        ("place.changed"). What isn't any of those is kept in unknown_events, for the welcome to say so."""
        from sprigcast.control.spec import known_event

        self.unknown_events = []
        if wanted == "all":
            self.events, self.event_names = set(EVENT_GROUPS), set()
        elif wanted == "none":
            self.events, self.event_names = set(), set()
        elif isinstance(wanted, list):
            self.events, self.event_names = set(), set()
            for entry in wanted:
                entry = str(entry)
                if entry in EVENT_GROUPS or entry in HIGH_VOLUME:
                    self.events.add(entry)
                elif "." in entry and known_event(entry):
                    self.event_names.add(entry)
                else:
                    self.unknown_events.append(entry)

    def _welcome(self) -> str:
        welcome: dict[str, Any] = {"api": self.api_version, "events": sorted(self.events | self.event_names)}
        if self.unknown_events:
            welcome["unknown"] = self.unknown_events
        return json.dumps({"welcome": welcome})

    def receive(self, text: str) -> Iterator[str | Close | Sleep]:
        try:
            message = json.loads(text)
        except ValueError:
            yield Close(4002, "Messages must be JSON.")
            return
        if not isinstance(message, dict):
            yield Close(4002, "Messages must be JSON objects.")
            return
        if not self.welcomed:
            asked = message.get("api", 0)
            if isinstance(asked, bool) or asked not in APIS:
                yield Close(4010, f"SprigCast speaks API {' or '.join(str(a) for a in APIS)}, not {asked!r}.")
                return
            self.api_version = int(asked)
        if self.api_version >= 1:
            message = flat(message)
        self.may_change = may_change(message)
        self.asked = actions_in(message)
        if not self.welcomed:
            if "pair" in message:
                device = self.pairing.redeem(message["pair"], message.get("name", "")) if self.pairing else None
                if device is None:
                    locked = self.pairing.locked_seconds() if self.pairing else 0
                    yield Close(4011, f"Too many wrong pairing codes: try again in {locked} s." if locked
                                else "Wrong or expired pairing code.")
                    return
                self.key = device.key
                log.info("control: paired %s (%s) with a code", device.name, device.id)
                yield json.dumps({"paired": {"key": device.key, "name": device.name}})
            elif self.password:
                answer = message.get("auth")
                right = False
                for secret in [self.password, *self.keys]:
                    if isinstance(answer, str) and secret and secrets.compare_digest(
                            answer, auth_string(secret, self.salt, self.challenge)):
                        right = True
                        self.key = "" if secret == self.password else secret
                if not right:
                    yield Close(4009, "Wrong password.")
                    return
            said = message.get("name")
            if isinstance(said, str):  # its own word for itself: kept short and printable, used only in the log
                self.name = "".join(c for c in said if c.isprintable()).strip()[:40]
            self._set_events(message.get("events", "all"))
            self.welcomed = True
            yield self._welcome()
            if "do" not in message:
                return
        if "events" in message and "do" not in message:
            self._set_events(message["events"])
            yield self._welcome()
            return
        if "steps" in message:
            for out in self._steps(message):
                yield self._shaped(out) if isinstance(out, str) else out
            return
        problem = self._needs_value(message)
        if problem is not None:
            yield self._shaped(json.dumps(problem))
            return
        self.api.later_ok = True  # this app's own message: a screenshot is made off the window's thread
        try:
            out = self.answer(message)
        finally:
            self.api.later_ok = False
        if isinstance(out, Later):
            yield out.map(lambda done: self._shaped(json.dumps(done, default=str)))
            return
        yield self._shaped(json.dumps(out, default=str))

    def _shaped(self, text: str) -> str:
        """An answer as this app's API version spells it (API 1: camelCase names)."""
        return json.dumps(camel_out(json.loads(text)), default=str) if self.api_version >= 1 else text

    def _needs_value(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """API 1: a set action given no value is refused (NEEDS_VALUE), never taken as a toggle."""
        needed = NEEDS_VALUE.get(message.get("do")) if self.api_version >= 1 else None
        if needed is None or message.get(needed[0]) is not None:
            return None
        key, toggle = needed
        return {"id": message.get("id"), "ok": False, "error": {
            "code": "bad_request", "message": f"{key} is missing (to toggle, use {toggle}).", "field": key,
            "reason": "missing"}}

    def _steps(self, message: dict[str, Any]) -> Iterator[str | Close | Sleep]:
        """{"steps": [{"do": ...}, {"wait": 5000}, ...]}: run them in order, waiting where asked.

        Answers once, at the end, with every step's answer. stopOnError (default true) stops at the
        first failure. Other messages keep working while a list waits."""
        steps = message.get("steps")
        problem = None
        dry_run = message.get("dry_run", message.get("dryRun")) is True
        one_step = message.get("one_step", message.get("oneStep")) is True
        if (dry_run or one_step) and isinstance(steps, list) and steps and len(steps) <= MAX_STEPS:
            refused = next((self._needs_value(step) for step in steps if isinstance(step, dict)
                            and self._needs_value(step) is not None), None)
            if any(not isinstance(step, dict) or "wait" in step for step in steps):
                problem = "Steps taken as one can't wait: only actions."
            elif refused is not None:
                yield json.dumps({"id": message.get("id"), "ok": False, "error": refused["error"]})
                return
            else:
                self.api.caller = self
                try:
                    result = self.api.run_batch(steps, dry_run)
                finally:
                    self.api.caller = None
                ok = all(r["ok"] for r in result["steps"]) and len(result["steps"]) == len(steps)
                yield json.dumps({"id": message.get("id"), "ok": ok, "result": result}, default=str)
                return
            yield json.dumps({"id": message.get("id"), "ok": False, "error": {"code": "bad_request", "message": problem}})
            return
        if not isinstance(steps, list) or not steps:
            problem = "steps must be a list of actions and waits."
        elif len(steps) > MAX_STEPS:
            problem = f"At most {MAX_STEPS} steps."
        elif sum(float(s.get("wait", 0) or 0) for s in steps if isinstance(s, dict)
                 and isinstance(s.get("wait", 0), (int, float))) > MAX_WAIT_MS:
            problem = f"The waits add up to more than {MAX_WAIT_MS // 60000} minutes."
        if problem:
            yield json.dumps({"id": message.get("id"), "ok": False, "error": {"code": "bad_request", "message": problem}})
            return
        stop = message.get("stopOnError", True) is not False
        results: list[dict[str, Any]] = []
        for step in steps:
            if isinstance(step, dict) and "wait" in step and "do" not in step:
                wait = step["wait"]
                if isinstance(wait, bool) or not isinstance(wait, (int, float)) or wait < 0:
                    results.append({"ok": False, "error": {"code": "bad_request", "message": "wait is milliseconds."}})
                    if stop:
                        break
                    continue
                yield Sleep(wait / 1000)
                results.append({**({"id": step["id"]} if "id" in step else {}), "ok": True, "waited": wait})
                continue
            result = self._needs_value(step) if isinstance(step, dict) else None
            result = result or answer(self.api, step if isinstance(step, dict) else {})
            if not (isinstance(step, dict) and "id" in step):  # a step's own id comes back with its answer
                result.pop("id", None)
            results.append(result)
            if stop and not result["ok"]:
                break
        yield json.dumps({"id": message.get("id"), "ok": all(r["ok"] for r in results) and len(results) == len(steps),
                          "result": {"steps": results}}, default=str)

    def answer(self, message: dict[str, Any]) -> dict[str, Any]:
        self.api.caller = self  # which app asks (phone.log files its lines by the asker's paired name)
        try:
            return answer(self.api, message)
        finally:
            self.api.caller = None


def answer(api: NativeApi, message: dict[str, Any]) -> dict[str, Any]:
    """Run one {"do": ..., fields} message: {"id", "ok", "result"} or {"id", "ok": false, "error"}."""
    out: dict[str, Any] = {"id": message.get("id")}
    name = message.get("do")
    try:
        if not isinstance(name, str):
            raise _bad("do is missing: say which action, like {\"do\": \"bloom.show\", \"bloom\": \"BRB\"}.")
        data = {k: v for k, v in message.items() if k not in ("do", "id", EXACT)}
        data = _group_fields(name, data)
        own = api.actions.get(ACTION_ALIASES.get(name, name))
        found = own or _PLUGIN_ACTIONS.get(name)
        data = aliased(found.fields if found else None, data, exact=own is not None)
        result = api.run(name, data)
        if isinstance(result, Later):
            return _answer_later(out, result)
    except ApiError as exc:
        out.update(ok=False, error={"code": exc.code, "message": exc.message, **getattr(exc, "extra", {})})
        return out
    except Exception as exc:  # a bug must not drop the connection
        out.update(ok=False, error={"code": "failed", "message": f"{type(exc).__name__}: {exc}"})
        return out
    out["ok"] = True
    if result is not None:
        out["result"] = result
    return out


def _answer_later(out: dict[str, Any], result: Later) -> Later:
    """answer() for an action that answers Later: the same {"id", "ok", ...} once its work is done."""
    def then(future):
        done = dict(out)
        try:
            value = result.then(future)
        except ApiError as exc:
            done.update(ok=False, error={"code": exc.code, "message": exc.message, **getattr(exc, "extra", {})})
            return done
        except Exception as exc:  # noqa: BLE001  a bug must not drop the connection
            done.update(ok=False, error={"code": "failed", "message": f"{type(exc).__name__}: {exc}"})
            return done
        done["ok"] = True
        if value is not None:
            done["result"] = value
        return done

    return Later(result.job, then)


def commit_settings(host, sources, what: str = "sources") -> None:
    """Save and send these sources' new settings, nothing else changed (a plugin's own state, from a hotkey or an
    app): the light way when the host has it, else the whole commit."""
    light = getattr(host, "commit_settings", None)
    if light is not None:
        light(list(sources))
    else:
        host.commit(what)
