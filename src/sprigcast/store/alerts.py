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
    if event.kind not in KINDS or not settings.get(f"{event.kind}_on", True):
        return False
    if event.kind == "cheer" and event.amount < _n(settings, "min_bits", 1, 1, 1_000_000):
        return False
    if event.kind == "raid" and event.amount < _n(settings, "min_raid", 1, 0, 1_000_000):
        return False
    return True


def words(event: StreamEvent, settings: dict[str, Any]) -> tuple[str, str]:
    """(big line, small line) of an event's card."""
    template = str(settings.get(f"{event.kind}_text") or WORDS[event.kind])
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


@register(KIND)
class AlertsSource(Source):
    label = "Alerts"
    defaults = {**{f"{k}_on": True for k in KINDS}, **{f"{k}_text": WORDS[k] for k in KINDS},
                **{f"{k}_sound": "" for k in KINDS},
                "min_bits": 1, "min_raid": 1, "show_for": 6, "sound_level": 100,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#a970ff", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    ranges = {"show_for": (2, 30, 1, "s"), "sound_level": (0, 200, 5, "%"), "min_bits": (1, 100000, 1, ""),
              "min_raid": (1, 10000, 1, "")}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Follow", ("follow_text", "follow_sound")),
        ("Sub", ("sub_text", "sub_sound")),
        ("Resub", ("resub_text", "resub_sound")),
        ("Gift", ("gift_text", "gift_sound")),
        ("Cheer", ("cheer_text", "cheer_sound", "min_bits")),
        ("Raid", ("raid_text", "raid_sound", "min_raid")),
        ("Channel Points", ("redeem_text", "redeem_sound")),
        ("Sound", ("sound_level",)),
    )
    card_switches = {"Follow": "follow_on", "Sub": "sub_on", "Resub": "resub_on", "Gift": "gift_on",
                     "Cheer": "cheer_on", "Raid": "raid_on", "Channel Points": "redeem_on"}
    labels = {**{f"{n}_text": "Words" for n in KINDS}, **{f"{n}_sound": "Sound" for n in KINDS}}
    shows_when = {"follow_text": ("follow_on", (True,)), "follow_sound": ("follow_on", (True,)),
                  "sub_text": ("sub_on", (True,)), "sub_sound": ("sub_on", (True,)),
                  "resub_text": ("resub_on", (True,)), "resub_sound": ("resub_on", (True,)),
                  "gift_text": ("gift_on", (True,)), "gift_sound": ("gift_on", (True,)),
                  "cheer_text": ("cheer_on", (True,)), "cheer_sound": ("cheer_on", (True,)),
                  "raid_text": ("raid_on", (True,)), "raid_sound": ("raid_on", (True,)),
                  "redeem_text": ("redeem_on", (True,)), "redeem_sound": ("redeem_on", (True,)),
                  "min_bits": ("cheer_on", (True,)), "min_raid": ("raid_on", (True,))}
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
        big, small = words(simulated(simulation) if simulation else made_up("resub"), s)
        return paint_fitted(big, small, s, detail)

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        """Every kind it shows (those switched on), as each platform has it."""
        from sprigcast.events import simulations_for

        s = {**cls.defaults, **settings}
        return simulations_for([k for k in KINDS if s.get(f"{k}_on", True)])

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
        for kind in KINDS:  # read the sounds now, so the first alert of each kind isn't silent
            SOUNDS.get(str(settings.get(f"{kind}_sound") or ""))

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
        sound = str(settings.get(f"{event.kind}_sound") or "")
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
        level = _n(self.settings, "sound_level", 100, 0, 200) / 100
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
