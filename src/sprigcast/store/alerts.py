"""Alerts: a card on stream (and a sound) for each follow, sub, gift, cheer, raid and channel point redemption.

Add Alerts (+ → Plugins → Alerts): it gets a sprig of its own with the card in a top corner of your bloom. When one of
your Twitch events comes in (Connect Twitch in Settings → Stream), the card shows its words for Show for seconds,
with that kind's sound, then hides. Alerts wait their turn: they never stack, and gifts from one viewer that come
while they wait become one card ("Pal gifted 10 subs!").

    For each kind (Follow, Sub, Resub, Gift, Cheer, Raid, Redeem): on or off, its words, and a sound file
    Words can use {name} {subs} {bits} {viewers} {months} {reward} {tier} {amount}; their message is the small line
    Fewest bits / Fewest raiders   smaller cheers and raids get no alert (1 and 1)
    Show for       how long each card stays (6 s), Sound level (100 %)
    Style tab      the colours, font, text size and corners of SprigCast's other cards

Light on purpose: nothing is drawn while no alert shows; the card is painted once per alert, off the render thread;
sounds are read from their file once, on a helper, and kept (a few at most). Off screen, nothing is queued: events
that come while no Alerts leaf is on air are not saved up for later. Your Twitch events are read only while a
bloom has Alerts (or another plugin wants them).

Apps: {"do": "alerts.test", "kind": "follow"} shows a made-up one; alerts.skip ends the one showing; alerts.pause
holds the queue (the one showing finishes) and alerts.resume lets it go on.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import logging
import threading
import time
import weakref
from collections import OrderedDict, deque
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, painted
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, TWITCH_MISSING, StreamEvent, sample

log = logging.getLogger(__name__)

PLUGIN = {"id": "alerts", "name": "Alerts", "version": 1, "adds": "Source",
          "works_with": "Twitch follows, subs, gifts, cheers, raids and channel point redemptions",
          "about": "A card and a sound on stream for each follow, sub, gift, cheer, raid and redemption.",
          "new": "New: alerts for your Twitch events, drawn by SprigCast (no web page)."}

KIND = "alerts"
EVENT_READERS.add(KIND)  # a bloom with Alerts keeps your Twitch events read
H = cards.H
W = 900
KINDS = ("follow", "sub", "resub", "gift", "cheer", "raid", "redeem")
WORDS = {"follow": "{name} followed!", "sub": "{name} subscribed!", "resub": "{name} subscribed for {months}!",
         "gift": "{name} gifted {subs}!", "cheer": "{name} cheered {bits}!", "raid": "{name} is raiding with {viewers}!",
         "redeem": "{name} redeemed {reward}"}
# (user 2026-12-06 "for alerts you have twitch youtube and kick tabs and those have sub tabs for the alerts they
# support") each place's own kinds, words and sounds. Twitch keeps the plain keys (follow_on), the others a prefix
# (youtube_follow_on), so saved Twitch alerts carry over as they are.
PLACE_KINDS = {"twitch": KINDS, "youtube": ("follow", "sub", "resub", "gift"),
               "kick": ("follow", "sub", "gift", "raid")}
PLACE_WORDS = {"youtube": {"follow": "{name} subscribed!", "sub": "{name} became a member!",
                           "resub": "{name} has been a member for {months}!",
                           "gift": "{name} gifted {amount} memberships!"},
               "kick": {"follow": "{name} followed!", "sub": "{name} subscribed!", "gift": "{name} gifted {subs}!",
                        "raid": "{name} is hosting with {viewers}!"}}


def place_key(platform: str, kind: str, part: str) -> str:
    """The setting for one place's kind: "follow_on" on Twitch, "youtube_follow_on", "kick_raid_text"."""
    return f"{kind}_{part}" if platform in ("twitch", "") else f"{platform}_{kind}_{part}"


def _word(platform: str, kind: str) -> str:
    return PLACE_WORDS.get(platform, {}).get(kind) or WORDS[kind]


PLACE_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick"}
GAP_S = 0.6  # hidden between two alerts, so the next reads as new
MOST_WAITING = 30  # a raid of follow bots doesn't queue an hour of cards: the oldest waiting go
SOUND_RATE = 48000
SOUND_MOST_S = 15.0
SOUNDS_KEPT = 8


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def _plural(n: int, one: str, many: str) -> str:
    return f"a {one}" if n == 1 and one in ("sub", "viewer") else f"{n:,} {one if n == 1 else many}"


def wanted(event: StreamEvent, settings: dict[str, Any]) -> bool:
    """Does this event get an alert with these settings?"""
    if event.kind not in PLACE_KINDS.get(event.platform or "twitch", ()) or not settings.get(
            place_key(event.platform, event.kind, "on"), True):
        return False
    if event.kind == "cheer" and event.amount < _n(settings, "min_bits", 1, 1, 1_000_000):
        return False
    if event.kind == "raid" and event.amount < _n(settings, "min_raid", 1, 0, 1_000_000):
        return False
    return True


def words(event: StreamEvent, settings: dict[str, Any]) -> tuple[str, str]:
    """(big line, small line) of an event's card."""
    template = str(settings.get(place_key(event.platform, event.kind, "text")) or _word(event.platform, event.kind))
    name = event.user or "Someone"
    fill = {"name": name, "amount": f"{event.amount:,}", "subs": _plural(event.amount, "sub", "subs"),
            "bits": _plural(event.amount, "bit", "bits"), "viewers": _plural(event.amount, "viewer", "viewers"),
            "months": _plural(event.amount, "month", "months"), "reward": event.reward or "a reward",
            "tier": "Prime" if event.tier == "prime" else f"Tier {event.tier or 1}"}
    try:
        big = template.format_map(_Missing(fill))
    except (ValueError, IndexError):  # a stray { in their words: show them as typed
        big = template
    small = event.text.strip()
    return big.strip()[:90], small[:120]


class _Missing(dict):
    def __missing__(self, key):
        return "{" + key + "}"


# Sounds ------------------------------------------------------------------------------------------------------

class _Sounds:
    """path -> float32 stereo samples at 48 kHz, read on a helper thread and kept (the newest few)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._kept: OrderedDict[str, np.ndarray | None] = OrderedDict()
        self._reading: set[str] = set()

    def get(self, path: str) -> np.ndarray | None:
        """The samples, or None (not read yet: reading starts now; or not a sound)."""
        if not path:
            return None
        with self._lock:
            if path in self._kept:
                self._kept.move_to_end(path)
                return self._kept[path]
            if path in self._reading:
                return None
            self._reading.add(path)
        from sprigcast.core import workers

        workers.run(self._read, path, name="alert-sound")
        return None

    def _read(self, path: str) -> None:
        samples = None
        try:
            samples = read_sound(path)
        except Exception as exc:  # noqa: BLE001 (gone, not a sound...)
            log.info("alert sound not read (%s)", type(exc).__name__)  # no file names in the log
        with self._lock:
            self._reading.discard(path)
            self._kept[path] = samples
            while len(self._kept) > SOUNDS_KEPT:
                self._kept.popitem(last=False)


def read_sound(path: str) -> np.ndarray:
    import av

    from sprigcast.sources.media import sound_resampler

    most = int(SOUND_MOST_S * SOUND_RATE)
    pieces, got = [], 0
    with av.open(path) as box:
        stream = next(s for s in box.streams if s.type == "audio")
        resampler = sound_resampler(SOUND_RATE)
        for frame in box.decode(stream):
            for out in resampler.resample(frame):
                block = out.to_ndarray().reshape(-1, 2)
                pieces.append(block)
                got += len(block)
            if got >= most:
                break
    if not pieces:
        raise ValueError("no sound in it")
    return np.ascontiguousarray(np.concatenate(pieces)[:most], dtype=np.float32)


SOUNDS = _Sounds()


# The queue and the card --------------------------------------------------------------------------------------

@dataclass
class Showing:
    event: StreamEvent
    since: float = 0.0  # time.monotonic() it came on screen (0: waiting)
    sound: str = ""
    extra: list[str] = field(default_factory=list)


_WALLS: weakref.WeakSet = weakref.WeakSet()  # the Alerts leaves on air
_PAUSED = [False]


def _heard(event: StreamEvent) -> None:
    """Every stream event, on the UI thread: each Alerts leaf on air queues it."""
    for wall in list(_WALLS):
        wall.offer(event)


EVENTS.listen(_heard)


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0):
    look = cards.look_of(settings)
    shown = cards.Words(big, small)
    return cards.paint(cards.card_width([shown], look), shown, detail=detail, look=look)


# The pop-up: a card per place's alert (its switch on the title line), grouped in a tab per place
ALERT_NAMES = {"twitch": {"follow": "Follow", "sub": "Sub", "resub": "Resub", "gift": "Gift", "cheer": "Bits",
                          "raid": "Raid", "redeem": "Points"},
               "youtube": {"follow": "Subscriber", "sub": "Member", "resub": "Milestone", "gift": "Gift"},
               "kick": {"follow": "Follow", "sub": "Sub", "gift": "Gift", "raid": "Host"}}
_ALL = [(p, k) for p, ks in PLACE_KINDS.items() for k in ks]
_EXTRA = {"cheer": ("min_bits",), "raid": ("min_raid",)}


def _card(p: str, k: str) -> str:
    return f"{PLACE_NAMES[p]} {ALERT_NAMES[p][k]}"


# (user 2026-12-06 "tab at the top, with the ones that are registered and when you select it shows the others then
# sound and style is a sub of the event", "look over the net to see best format") as Streamlabs and StreamElements
# lay alerts out: place, then its alert, then that alert's Alert | Sound | Style; what all alerts share (their
# look, the overall sound level) under All Alerts. An alert's Style is All Alerts' look until "Own Look" is on.
OWN_LOOK = ("text_color", "card_color", "accent_color")
LOOK_DEFAULTS = {"text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#a970ff"}
CARDS = (*((card, (place_key(p, k, "text"), *(_EXTRA.get(k, ()) if p == "twitch" else ())))
           for p, k in _ALL for card in (_card(p, k),)),
         *((f"{_card(p, k)} Sound", (place_key(p, k, "sound"), place_key(p, k, "volume"))) for p, k in _ALL),
         *((f"{_card(p, k)} Style", tuple(place_key(p, k, part) for part in OWN_LOOK)) for p, k in _ALL),
         ("Sound", ("sound_level",)))
TABS = (*((PLACE_NAMES[p], tuple((ALERT_NAMES[p][k], (_card(p, k), f"{_card(p, k)} Sound", f"{_card(p, k)} Style"))
                                 for k in ks)) for p, ks in PLACE_KINDS.items()),
        ("All Alerts", ("Sound", "Looks", "Before and After", "Colors", "Text and Shape", "Style Rules")))
TAB_NAMES = {**{_card(p, k): "Alert" for p, k in _ALL}, **{f"{_card(p, k)} Sound": "Sound" for p, k in _ALL},
             **{f"{_card(p, k)} Style": "Style" for p, k in _ALL}}
CARD_SWITCHES = {**{_card(p, k): place_key(p, k, "on") for p, k in _ALL},
                 **{f"{_card(p, k)} Style": place_key(p, k, "own_look") for p, k in _ALL}}
LABELS = {**{place_key(p, k, "text"): "Words" for p, k in _ALL}, **{place_key(p, k, "sound"): "Sound" for p, k in _ALL},
          **{place_key(p, k, "volume"): "Volume" for p, k in _ALL},
          **{place_key(p, k, part): part.replace("_color", "").title() for p, k in _ALL for part in OWN_LOOK},
          "min_bits": "Fewest Bits", "min_raid": "Fewest Raiders", "sound_level": "All Alerts Volume"}
SHOWS_WHEN = {**{place_key(p, k, "text"): (place_key(p, k, "on"), (True,)) for p, k in _ALL},
              **{place_key(p, k, part): (place_key(p, k, "own_look"), (True,)) for p, k in _ALL for part in OWN_LOOK},
              "min_bits": ("cheer_on", (True,)), "min_raid": ("raid_on", (True,))}


def event_settings(settings: dict[str, Any], event: StreamEvent) -> dict[str, Any]:
    """The settings an alert is drawn with: All Alerts' look, or that alert's own colours when Own Look is on."""
    if not settings.get(place_key(event.platform, event.kind, "own_look")):
        return settings
    own = {part: settings.get(place_key(event.platform, event.kind, part)) for part in OWN_LOOK}
    return {**settings, **{part: value for part, value in own.items() if value}}


@register(KIND)
class AlertsSource(Source):
    label = "Alerts"
    defaults = {**{place_key(p, k, "on"): True for p, ks in PLACE_KINDS.items() for k in ks},
                **{place_key(p, k, "text"): _word(p, k) for p, ks in PLACE_KINDS.items() for k in ks},
                **{place_key(p, k, "sound"): "" for p, ks in PLACE_KINDS.items() for k in ks},
                **{place_key(p, k, "volume"): 100 for p, ks in PLACE_KINDS.items() for k in ks},
                **{place_key(p, k, "own_look"): False for p, ks in PLACE_KINDS.items() for k in ks},
                **{place_key(p, k, part): LOOK_DEFAULTS[part] for p, ks in PLACE_KINDS.items() for k in ks
                   for part in OWN_LOOK},
                "min_bits": 1, "min_raid": 1, "show_for": 6, "sound_level": 100,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#a970ff", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    ranges = {"show_for": (2, 30, 1, "s"), "sound_level": (0, 200, 5, "%"), "min_bits": (1, 100000, 1, ""),
              "min_raid": (1, 10000, 1, ""),
              **{place_key(p, k, "volume"): (0, 200, 5, "%") for p, ks in PLACE_KINDS.items() for k in ks}}
    place_tabs = True  # only the places you're signed in to get a tab
    # (user 2026-12-06) a tab per place, its alerts as sub-tabs; each alert's card holds its switch, words, sound
    cards = CARDS
    tabs = TABS
    tab_names = TAB_NAMES
    card_switches = CARD_SWITCHES
    labels = LABELS
    shows_when = SHOWS_WHEN
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    own_sprig_corner = "top_right"
    own_sprig_height = 0.14
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A resub's card (or the Simulate pick's) in these settings' look (the pop-up's Preview): no real alert is
        waited for."""
        from sprigcast.events import sample as made_up
        from sprigcast.events import simulated

        s = {**cls.defaults, **settings}
        event = simulated(simulation) if simulation else made_up("resub")
        big, small = words(event, s)
        return paint_fitted(big, small, event_settings(s, event), detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        """Every kind it shows (those switched on), as each platform has it."""
        from sprigcast.events import simulations_for

        s = {**cls.defaults, **settings}
        return [sim for sim in simulations_for(KINDS)
                if s.get(place_key(sim[2], sim[0].split(":")[1], "on"), True)]

    def simulate(self, simulation: str) -> bool:
        """The made-up event waits its turn like a real one, with its card and sound; nothing reaches a platform."""
        from sprigcast.events import simulated

        try:
            event = simulated(simulation)
        except ValueError:
            return False
        return self.offer(event, test=True)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._lock = threading.Lock()
        self._waiting: deque[Showing] = deque()
        self._now: Showing | None = None
        self._ended_at = 0.0
        self._skip = False
        self._hidden_key: tuple | None = None
        self._w = W
        self._sound: np.ndarray | None = None  # what's playing, read by the mixer thread
        self._sound_at = 0
        self._sound_volume = 1.0  # the playing alert's own Volume
        self._quiet: np.ndarray | None = None
        self.status = "waiting for an alert"
        _WALLS.add(self)  # until the engine puts it to sleep (not on air)

    @property
    def size(self) -> tuple[int, int]:
        return self._w, H

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()
        for place, kinds in PLACE_KINDS.items():  # read the sounds now, so the first alert of each isn't silent
            for kind in kinds:
                SOUNDS.get(str(settings.get(place_key(place, kind, "sound")) or ""))

    # On air and off -----------------------------------------------------------------------------------------

    def wake(self) -> None:
        _WALLS.add(self)
        self.update(self.settings)

    def sleep(self) -> None:
        _WALLS.discard(self)
        with self._lock:
            self._waiting.clear()
            self._now = None
        self._sound = None
        self._frame.release()

    def stop(self) -> None:
        self.sleep()

    # Events in (UI thread) ------------------------------------------------------------------------------------

    def offer(self, event: StreamEvent, test: bool = False) -> bool:
        settings = self.settings
        if not test and not wanted(event, settings):
            return False
        sound = str(settings.get(place_key(event.platform, event.kind, "sound")) or "")
        SOUNDS.get(sound)  # start reading it while it waits
        with self._lock:
            if event.kind == "gift" and event.user:  # more gifts from one viewer while they wait: one card
                for waiting in self._waiting:
                    if waiting.event.kind == "gift" and waiting.event.user_id == event.user_id:
                        waiting.event = replace(waiting.event, amount=waiting.event.amount + event.amount)
                        return True
            self._waiting.append(Showing(event, sound=sound))
            while len(self._waiting) > MOST_WAITING:
                self._waiting.popleft()
        return True

    def skip(self) -> None:
        self._skip = True

    # The picture (render thread) ------------------------------------------------------------------------------

    def _next(self, now: float) -> Showing | None:
        with self._lock:
            current = self._now
            if current is not None and (self._skip or now - current.since >= _n(self.settings, "show_for", 6, 2, 30)):
                self._now, current, self._ended_at = None, None, now
                self._sound = None
            self._skip = False
            if current is None and self._waiting and not _PAUSED[0] and now - self._ended_at >= GAP_S:
                current = self._now = self._waiting.popleft()
                current.since = now
                samples = SOUNDS.get(current.sound)
                if samples is not None:
                    event = current.event
                    self._sound_volume = _n(self.settings, place_key(event.platform, event.kind, "volume"), 100, 0,
                                            200) / 100
                    self._sound_at, self._sound = 0, samples
            return current

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        showing = self._next(time.monotonic())
        if showing is None:
            missing = TWITCH_MISSING[0]
            self.status = f"{len(self._waiting)} waiting" if self._waiting else (
                f"Connect Twitch again once so {missing} show (Settings → Stream)" if missing
                else "waiting for an alert")
            key = ("hidden", self._w)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(self._w, H)
        self._hidden_key = None
        self.status = "showing an alert"
        big, small = words(showing.event, settings)
        settings = event_settings(settings, showing.event)
        key = (big, small, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_fitted, big, small, dict(settings), self.detail)
        if frame is not None:
            self._w = int(frame.shape[1])
        return frame

    # Sound (mixer thread) -------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        sound = self._sound
        if sound is None:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        at = self._sound_at
        block = sound[at:at + count]
        self._sound_at = at + count
        if len(block) < count:
            self._sound = None
            block = np.concatenate([block, np.zeros((count - len(block), 2), dtype=np.float32)])
        level = _n(self.settings, "sound_level", 100, 0, 200) / 100 * self._sound_volume
        return block * level if level != 1 else block.copy()


# Apps ----------------------------------------------------------------------------------------------------------


def _walls(api) -> list:
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Alerts first (+ → Plugins → Alerts).")
    return list(_WALLS)


def _test(api, data):
    kind = str(data.get("kind") or "follow")
    if kind not in KINDS:
        raise ApiError("bad_request", f"kind: one of {', '.join(KINDS)}")
    walls = _walls(api)
    if not walls:
        raise ApiError("not_allowed", "Alerts isn't on air.")
    for wall in walls:
        wall.offer(sample(kind), test=True)
    return {"sent": kind}


def _skip(api, data):
    for wall in _walls(api):
        wall.skip()
    return {}


def _pause(api, data):
    _walls(api)
    _PAUSED[0] = True
    return {"paused": True}


def _resume(api, data):
    _walls(api)
    _PAUSED[0] = False
    return {"paused": False}


register_action("alerts.test", "Show a made-up alert (follow, sub, resub, gift, cheer, raid, redeem).",
                {"kind": "string"}, _test)
register_action("alerts.skip", "End the alert showing now.", {}, _skip)
register_action("alerts.pause", "Hold the alerts waiting (the one showing finishes).", {}, _pause)
register_action("alerts.resume", "Let the waiting alerts show again.", {}, _resume)
