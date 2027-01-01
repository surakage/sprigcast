"""Alerts: a card on stream (and a sound) for each follow, sub, gift, cheer, raid and channel point redemption.

Add Alerts (+ → Plugins → Alerts): it gets a sprig of its own with the card in a top corner of your bloom. When one of
your Twitch events comes in (Connect Twitch in Settings › Going Live › Destinations), the card shows its words for Show for seconds,
with that kind's sound, then hides. Alerts wait their turn: they never stack, and gifts from one viewer that come
while they wait become one card ("Pal gifted 10 subs!").

    For each kind (Follow, Sub, Resub, Gift, Cheer, Raid, Redeem): on or off, its words, a sound file, and a
    picture: a GIF, an image (PNG, JPG, WebP) or a video (MP4, WebM with see-through, MOV) shown with the words on it
    Layout         (user 2026-12-20, as Streamlabs lays them out) Text Over Picture (the default), Picture Above
                   Text, Text Above Picture, Picture to the Left, Manual (Picture X/Y and Text X/Y, 0-100: where in
                   the box each sits, never outside it) or Card on Picture (the card, Words at top/middle/bottom)
    Picture size   how tall the picture is shown (360)
    Motion tab     Moving Scene (Sunny Beach, Snowy Pines, Firefly Canopy, Falling Leaves, Confetti Party, Starry
                   Night: our own art, drawn while the alert shows), Comes In (Fade, Zoom, Slide Up), Text Animation
                   (Pop, Bounce, Wiggle, Pulse, Wave) and Text Delay
    Text tab       a Text Style to start from (Match the Scene, Sunny, Snow, Canopy...) and its Font, Text Color,
                   Outline Color and Text Size (empty: the style's)
    Versions       any alert can have more of itself (core/alert_versions.py): an amount or more, an exact amount, a
                   tier, a reward or at random, each with its own words, sound, picture and time. An amount's own
                   version shows even under Fewest bits. The five old Exact Bits slots are read as versions
    My Alerts      alerts you name yourself, played by a chat command, a hotkey, a Sprout or an app (alerts.play)
    Effect         (user 2026-12-31) a celebration over the whole canvas while it shows (core/alert_effects.py), with its
                   own sound under the alert's (Effect Sound). An Alert Effects sprig (+ → Plugins) draws it
    A video with sound and no sound file of its own plays its own sound.
    Words can use {name} {subs} {bits} {viewers} {months} {reward} {tier} {amount} {money}; their message is the small line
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
import zlib
from collections import OrderedDict, deque
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import alert_effects, alert_stage, alert_versions, avatars, cards, drawn, family, painted, style
from sprigcast.core import showing as on_screen
from sprigcast.core.source import Source, register
from sprigcast.plugin_hooks import live_for_viewers, register_event_watcher, register_hotkeys
from sprigcast.events import EVENT_READERS, EVENTS, TWITCH_MISSING, StreamEvent, sample

log = logging.getLogger(__name__)

PLUGIN = {"id": "alerts", "name": "Alerts", "version": 92, "adds": "Source",
          "platforms": ("twitch", "youtube", "kick", "tiktok"),
          "works_with": "Twitch, YouTube and Kick follows, subs, gifts, cheers, raids, Super Chats and redemptions; "
                        "TikTok follows, subs, gifts, shares and likes through TikFinity",
          "about": "A card and a sound on stream for each follow, sub, gift, cheer, raid and redemption, and alerts of your own.",
          "new": "Sounds get ready a moment after you switch gardens, so the switch has less to do. Before: Preview and Test show an alert's Effect and play its sound. Before: Effects: any alert or version can set off a celebration over the whole screen (Fireworks, Confetti Pop, Sparkle Burst, Gem Shower, Balloon Lift, Coin Rain, Heart Rain), with its own sound. Add Alert Effects from Plugins once to show them. Before: A redeem whose points go back, such as a second Roll Call in one day, no longer shows its Points alert. Before: Kick has a Points alert too, off until you switch it on. Before: New settings: every alert is a card, with versions of its own (1,000 Bits, Tier 3, a reward) and alerts you make yourself. Before: A Hype Train alert (off until you switch it on). Before: Test plays the alert in the Preview, moving and with its sound. An alert stays up until its sound has played all the way through. Before: On Build its card shows only while you right-click it and pick Show Sample, so it never covers the canvas. Before: Simpler settings: a step for each place with its alerts in one list (on, Big Message, sound); the arrow opens one."}

KIND = "alerts"
EVENT_READERS.add(KIND)  # a bloom with Alerts keeps your Twitch events read
H = cards.H
W = 760  # (user 2026-12-24 "it does not have to look that long")
KINDS = ("follow", "sub", "resub", "gift", "cheer", "raid", "redeem")
WORDS = {"follow": "{name} followed!", "sub": "{name} subscribed!", "resub": "{name} subscribed for {months}!",
         "gift": "{name} gifted {subs}!", "cheer": "{name} cheered {bits}!", "raid": "{name} is raiding with {viewers}!",
         "redeem": "{name} redeemed {reward}", "share": "{name} shared the LIVE!", "likes": "{amount} likes!",
         "hello": "{name} says hi!", "hype": "A Hype Train is here!", "mine": "{alert}"}
SUB_WORDS = "{message}"  # the small line under them: what the viewer wrote, if they did
SOUND_LATE_S = 2.0  # a sound still being read when its alert comes on may start this late
PLACE_S = 0.35  # an alert's new box is known this long before it shows: its places move first
BOX_LATE_S = 1.5
GAP_S = 0.6  # hidden between two alerts, so the next reads as new
MOST_WAITING = 30  # a raid of follow bots doesn't queue an hour of cards: the oldest waiting go
SOUND_RATE = 48000
SOUND_MOST_S = 180.0  # (user 2026-12-29 "so it plays all the way through") the alert stays up as long as it plays
SOUNDS_KEPT = 8
SOUND_BYTES = 64 * 2**20  # all kept sounds together (~3 minutes); the newest is always kept
PRELOAD_AFTER_S = 2.0  # a garden just loaded: its own start comes first (Dew, build 17: seven sounds were read in the
                       # middle of the first switch to Main). An alert that comes meanwhile reads its own at once
PRELOAD_GAP_S = 0.25  # between sounds read ahead (preload): a first load of Main read eight back to back while every
                      # thread waited 865 ms (Dew, build 16 trial 3); one an alert needs now goes first, no gap
PICTURE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".apng", ".bmp"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".m4v", ".avi"}
MEDIA_KEPT = 4  # pictures kept made (each at most MOST_FRAMES frames)
MOST_FRAMES = 240  # a long GIF keeps its first 240 frames (it loops on them)
# Memory: each frame is kept unpacked (width x height x 4 bytes), so a 240-frame GIF at the default 360 px is ~124 MB
# and at 1080 px over 1 GB. A picture keeps at most PICTURE_BYTES: past that, every 2nd (3rd...) frame is kept, each
# shown for the frames it stands for, so the loop keeps its length and speed, only fewer steps. All kept pictures
# together stay under KEPT_BYTES (the newest is always kept).
PICTURE_BYTES = 48 * 2**20
KEPT_BYTES = 128 * 2**20
TEXT_AT = (("top", "Top"), ("middle", "Middle"), ("bottom", "Bottom"))
# (user 2026-12-06 "for alerts you have twitch youtube and kick tabs and those have sub tabs for the alerts they
# support") each place's own kinds, words, sounds and pictures. Twitch keeps the plain keys (follow_on), the others a
# prefix (youtube_follow_on), so saved Twitch alerts carry over as they are.
# (#1286) YouTube: new subscribers, members, milestones, gifted memberships, Super Chats and Stickers; Kick: follows,
# subs, resubs, gifts and Kicks. Kick sends no host event, so it has no Host alert.
# (plan part 5, user 2026-12-25 "a true partner critter that supports you through sprigcast") Partner Hello: a viewer
# who has a partner critter gets a card with it on their first chat line of the day (read from chat, never sent to
# the event bus). Viewers without a partner get none. It has no sound until one is picked.
HELLO = "hello"
HYPE = "hype"  # (user 2026-12-29 "Add all five") Twitch says a Hype Train started; off until it's switched on
MINE = alert_versions.MINE_KIND  # one of My Alerts: reward = its name, reward_id = its id
PLACE_KINDS = {"twitch": (*KINDS, HELLO, HYPE), "youtube": ("follow", "sub", "resub", "gift", "cheer", HELLO),
               "kick": ("follow", "sub", "resub", "gift", "cheer", "redeem", HELLO),
               # (user 2026-12-16) TikTok through the TikFinity app: a gift is a "cheer" worth coins, shares count
               # once a viewer a session, likes only at each milestone (chat/tikfinity.py)
               "tiktok": ("follow", "sub", "resub", "cheer", "share", "likes", HELLO)}
OFF_AT_FIRST = {("twitch", HYPE), ("kick", "redeem")}  # added later: a stream set up before is as it was
PLACE_NAMES = {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok"}
WRAP_LINES = 3  # the alert's line under the name wraps onto up to this many lines, smaller, before anything is cut
SAY_MOST = 200  # letters of a viewer's message kept for the card (3 small lines hold about this many)
PLACE_COLOURS = {"Twitch": "#a970ff", "YouTube": "#ff4e45", "Kick": "#53fc18", "TikTok": "#25f4ee"}  # (173) the chip in its place's colour
PLACE_WORDS = {"youtube": {"follow": "{name} subscribed!", "sub": "{name} became a member!",
                           "resub": "{name} has been a member for {months}!",
                           "gift": "{name} gifted {amount} memberships!",
                           "cheer": "{name} sent a Super Chat of {money}!"},
               "kick": {"follow": "{name} followed!", "sub": "{name} subscribed!", "gift": "{name} gifted {subs}!",
                        "cheer": "{name} sent {money}!"},
               "tiktok": {"cheer": "{name} sent {reward}!", "likes": "{amount} likes! Thanks, {name}!"}}


def place_key(platform: str, kind: str, part: str) -> str:
    """The setting for one place's kind: "follow_on" on Twitch, "youtube_follow_on", "kick_raid_media"."""
    return f"{kind}_{part}" if platform in ("twitch", "") else f"{platform}_{kind}_{part}"


EXACT_SLOTS = alert_versions.OLD_SLOTS
EXACT_PARTS = ("amount", "text", "media", "sound", "scene")


def exact_key(n: int, part: str) -> str:
    return f"bits{n}_{part}"


def _word(platform: str, kind: str) -> str:
    return PLACE_WORDS.get(platform, {}).get(kind) or WORDS[kind]


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        return min(high, max(low, float(settings.get(key, default))))
    except (TypeError, ValueError):
        return default


def _plural(n: int, one: str, many: str) -> str:
    return f"a {one}" if n == 1 and one in ("sub", "viewer") else f"{n:,} {one if n == 1 else many}"


def _giver(event: StreamEvent) -> tuple[str, str]:
    """Who gifted, for joining their gifts: two viewers a platform gives no id for are still two viewers."""
    return event.platform or "twitch", event.user_id or event.user


def wanted(event: StreamEvent, settings: dict[str, Any]) -> bool:
    """Does this event get an alert with these settings?"""
    if event.kind == MINE:
        row = alert_versions.find(settings, event.reward_id)
        return row is not None and bool(row.get("on", True))
    if event.kind not in PLACE_KINDS.get(event.platform or "twitch", ()) or not settings.get(
            place_key(event.platform, event.kind, "on"), (event.platform or "twitch", event.kind) not in OFF_AT_FIRST):
        return False
    few = (event.kind == "cheer" and event.platform in ("twitch", "")
           and event.amount < _n(settings, "min_bits", 1, 1, 1_000_000)) or (
        event.kind == "raid" and event.amount < _n(settings, "min_raid", 1, 0, 1_000_000))
    return not few or alert_versions.amount_reached(settings, event)  # (user 2026-12-20) an amount with its own alert


def name_on(event: StreamEvent) -> str:
    """The name its card leads with: the viewer's, or what it is when nobody did it (a Hype Train, My Alerts)."""
    if event.kind == MINE:
        return event.reward or "My Alert"
    return event.user or ("Hype Train" if event.kind == HYPE else "Someone")


def words(event: StreamEvent, settings: dict[str, Any], mark: bool = False) -> tuple[str, str]:
    """(big line, small line) of an event's card; mark: the viewer's name marked for the card's accent (173)."""
    template = str(settings.get(place_key(event.platform, event.kind, "text")) or _word(event.platform, event.kind))
    who = event.user or ("Hype Train" if event.kind == HYPE else "Someone")
    name = cards.marked(who) if mark else who
    money = str(getattr(event, "money", "") or "")  # (#1286) "$5.00" for a Super Chat, "100 Kicks"
    fill = {"name": name, "amount": f"{event.amount:,}", "subs": _plural(event.amount, "sub", "subs"),
            "money": money or f"{event.amount:,}",
            "bits": money or _plural(event.amount, "bit", "bits"), "viewers": _plural(event.amount, "viewer", "viewers"),
            "months": _plural(event.amount, "month", "months"), "reward": event.reward or "a reward",
            "alert": event.reward or "My Alert",
            "tier": "Prime" if event.tier == "prime" else f"Tier {event.tier or 1}"}
    try:
        big = template.format_map(_Missing(fill))
    except (ValueError, IndexError):  # a stray { in their words: show them as typed
        big = template
    return big.strip()[:92], sub_words(event, settings, fill)[:120]


def sub_words(event: StreamEvent, settings: dict[str, Any], fill: dict[str, str] | None = None) -> str:
    """The small line: the viewer's message, or the streamer's own words round it (user 2026-12-22 "edit the messages
    and the sub messages")."""
    said = event.text.strip()
    template = str(settings.get(place_key(event.platform, event.kind, "sub_text"), SUB_WORDS))
    if template.strip() == SUB_WORDS:
        return said
    if "{message}" in template and not said and not template.replace("{message}", "").strip(" \"':-\u201c\u201d"):
        return ""  # only their message was asked for, and they wrote none
    try:
        return template.format_map(_Missing({**(fill or {"name": event.user or "Someone"}), "message": said})).strip()
    except (ValueError, IndexError):
        return template.strip()


def _kind_of(sound) -> str:
    """A sound file's type for the log ("mp3"), never its name: testers share these logs."""
    return Path(str(sound)).suffix.lstrip(".").lower() or "no type"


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
        self._queued: set[str] = set()  # read ahead (preload), not started yet

    def get(self, path: str) -> np.ndarray | None:
        """The samples, or None (not read yet: reading starts now; or not a sound)."""
        if not path:
            return None
        with self._lock:
            if path in self._kept:
                self._kept.move_to_end(path)
                return self._kept[path]
            now = path in self._queued  # waiting in a read-ahead: an alert wants it, so it goes first
            if now:
                self._queued.discard(path)
            elif path in self._reading:
                return None
            self._reading.add(path)
        if now:
            threading.Thread(target=self._read, args=(path,), name="alert-sound-now", daemon=True).start()
        else:
            _sound_lane().submit(self._read, path)
        return None

    def preload(self, paths) -> None:
        """Start reading these (each once; no more than are kept, or reading the rest would only push out the first),
        one at a time with PRELOAD_GAP_S between, on the alert sounds' lane. One an alert asks for meanwhile (get) is
        read at once, ahead of the rest."""
        wanted = []
        with self._lock:
            for path in list(dict.fromkeys(p for p in paths if p))[:SOUNDS_KEPT]:
                if path not in self._kept and path not in self._reading:
                    self._reading.add(path)
                    self._queued.add(path)
                    wanted.append(path)
        if wanted:
            _sound_lane().submit(self._read_ahead, wanted)

    def _read_ahead(self, paths: list[str]) -> None:
        pause = threading.Event()  # never set: its wait() is known to the stall watch as waiting, not work
        pause.wait(PRELOAD_AFTER_S)
        began, read = time.monotonic(), 0
        for path in paths:
            with self._lock:
                if path not in self._queued:
                    continue  # an alert asked for it, and it was read then
            if read:
                pause.wait(PRELOAD_GAP_S)
            with self._lock:
                if path not in self._queued:
                    continue
                self._queued.discard(path)
            self._read(path)
            read += 1
        log.info("alert sounds: %d read ahead in %.1f s, one at a time, from %.0f s after the garden loaded (%d asked for "
                 "by an alert first)", read, time.monotonic() - began, PRELOAD_AFTER_S, len(paths) - read)

    def _read(self, path: str) -> None:
        samples = None
        try:
            samples = read_sound(path)
        except Exception as exc:  # noqa: BLE001 (gone, not a sound...)
            log.info("alert sound not read (%s)", type(exc).__name__)  # no file names in the log
        with self._lock:
            self._reading.discard(path)
            self._kept[path] = samples
            while len(self._kept) > SOUNDS_KEPT or (
                    len(self._kept) > 1 and sum(s.nbytes for s in self._kept.values() if s is not None) > SOUND_BYTES):
                self._kept.popitem(last=False)


_lane: list = []


def _sound_lane():
    """Alert sounds are read one at a time on a lane of their own. A garden switch sent every alert's sound to the
    four shared workers at once, all decoding and resampling with Python's lock: three of Dew's four 1.4-2.6 s waits
    on build 14 had all four in read_sound."""
    if not _lane:
        from concurrent.futures import ThreadPoolExecutor

        _lane.append(ThreadPoolExecutor(max_workers=1, thread_name_prefix="alert-sounds"))
    return _lane[0]


def read_sound(path: str) -> np.ndarray:
    import av

    from sprigcast.sources.media import sound_resampler

    most = int(SOUND_MOST_S * SOUND_RATE)
    pieces, got = [], 0
    with av.open(path) as box:
        stream = next(s for s in box.streams if s.type == "audio")
        resampler = sound_resampler(SOUND_RATE)
        for n, frame in enumerate(box.decode(stream)):
            if n % 32 == 31:
                time.sleep(0.001)  # lets the window and the engine have Python's lock between pieces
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


def sound_seconds(path: str) -> float:
    """How long a sound (or a video's sound) is, from the file's own word: nothing is decoded. 0: none, or unreadable."""
    if not path:
        return 0.0
    try:
        import av

        with av.open(path) as box:
            stream = next(s for s in box.streams if s.type == "audio")
            long = float(stream.duration * stream.time_base) if stream.duration else (box.duration or 0) / 1_000_000
        return min(SOUND_MOST_S, max(0.0, long))
    except Exception as exc:  # noqa: BLE001 (gone, not a sound...)
        log.info("alert sound's length not read (%s)", type(exc).__name__)
        return 0.0


# Pictures: a GIF, an image or a video under the words -----------------------------------------------------------

def is_video(path: str) -> bool:
    from pathlib import Path

    return Path(path).suffix.lower() in VIDEO_EXTS


def premultiplied_bgra(rgba: np.ndarray) -> np.ndarray:
    """An RGBA picture as the card's frames are: B, G, R, A with the colours multiplied by alpha."""
    out = np.empty_like(rgba)
    alpha = rgba[..., 3:4].astype(np.uint16)
    out[..., :3] = ((rgba[..., 2::-1].astype(np.uint16) * alpha + 127) // 255).astype(np.uint8)
    out[..., 3] = rgba[..., 3]
    return out


def upright(image):
    """A photo turned the way its camera says it was held (phones save a portrait photo sideways, with a tag)."""
    from PIL import ImageOps

    try:
        return ImageOps.exif_transpose(image)
    except Exception:  # noqa: BLE001 (a broken tag: the picture as it's saved)
        return image


def video_picture(frame, stream, tall: int) -> np.ndarray:
    """One picture of a video as a player shows it, premultiplied BGRA, `tall` pixels high: its pixels' own shape
    counted in (a 1024 x 576 DVD-style video is wider than its pixels say), and turned as the phone was held."""
    from sprigcast.core.frames import picture_array

    try:
        pixel = float(stream.sample_aspect_ratio or 1) or 1.0
    except (AttributeError, TypeError, ValueError, ZeroDivisionError):
        pixel = 1.0
    turns = round((getattr(frame, "rotation", 0) or 0) / 90) % 4  # counter-clockwise quarters
    wide, high = max(1.0, frame.width * pixel), max(1, frame.height)
    if turns % 2:  # lying on its side: its width becomes the shown height
        w, h = tall, max(2, round(tall * high / wide) // 2 * 2)
    else:
        w, h = max(2, round(tall * wide / high) // 2 * 2), tall
    rgba = picture_array(frame, format="rgba", width=w, height=h)
    return premultiplied_bgra(np.ascontiguousarray(np.rot90(rgba, turns)) if turns else rgba)


def read_picture(path: str, tall: int) -> tuple[list[np.ndarray], list[float]]:
    """A GIF or image: its frames (premultiplied BGRA, `tall` pixels high) and each one's seconds."""
    from PIL import Image, ImageSequence

    frames, seconds = [], []
    with Image.open(path) as image:
        held = upright(image)  # turned as the phone was held: its width at `tall` is what each frame costs
        w = max(1, round(held.width * tall / max(1, held.height)))
        count = min(int(getattr(image, "n_frames", 1) or 1), MOST_FRAMES)
        step = max(1, -(-count * w * tall * 4 // PICTURE_BYTES))  # every step-th frame fits PICTURE_BYTES
        for i, frame in enumerate(ImageSequence.Iterator(image)):
            if i >= count:
                break
            shown = max(0.02, float(frame.info.get("duration", 100) or 100) / 1000)
            if i % step:  # a frame left out: the kept one before it stays up for its time too
                seconds[-1] += shown
                continue
            rgba = upright(frame).convert("RGBA")
            w = max(1, round(rgba.width * tall / max(1, rgba.height)))
            rgba = rgba.resize((w, tall), Image.Resampling.LANCZOS)
            frames.append(premultiplied_bgra(np.asarray(rgba, dtype=np.uint8)))
            seconds.append(shown)
    if not frames:
        raise ValueError("no picture in it")
    return frames, seconds


def _picture_bytes(made) -> int:
    return sum(frame.nbytes for frame in made[0]) if made else 0


class _Pictures:
    """path, height -> (frames, seconds) of a GIF or image, read on a helper thread and kept (the newest few)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._kept: OrderedDict[tuple, tuple | None] = OrderedDict()
        self._reading: set[tuple] = set()

    def get(self, path: str, tall: int):
        key = (path, tall)
        if not path:
            return None
        with self._lock:
            if key in self._kept:
                self._kept.move_to_end(key)
                return self._kept[key]
            if key in self._reading:
                return None
            self._reading.add(key)
        from sprigcast.core import workers

        workers.run(self._read, key, name="alert-picture")
        return None

    def _read(self, key: tuple) -> None:
        made = None
        try:
            made = read_picture(*key)
        except Exception as exc:  # noqa: BLE001 (gone, not a picture...)
            log.info("alert picture not read (%s)", type(exc).__name__)  # no file names in the log
        with self._lock:
            self._reading.discard(key)
            self._kept[key] = made
            while len(self._kept) > MEDIA_KEPT or (
                    len(self._kept) > 1 and sum(_picture_bytes(m) for m in self._kept.values()) > KEPT_BYTES):
                self._kept.popitem(last=False)


PICTURES = _Pictures()


class VideoPlayer:
    """A video played once while its alert shows: decoded on a thread of its own at its own pace, the newest
    picture kept (premultiplied BGRA, `tall` pixels high). Nothing is kept once the alert ends."""

    def __init__(self, path: str, tall: int):
        self.path, self.tall = path, tall
        self.latest: np.ndarray | None = None
        self.count = 0  # pictures shown so far (a new one each time it goes up)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="Alert video", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            import av

            with av.open(self.path) as box:
                stream = next(s for s in box.streams if s.type == "video")
                stream.thread_type = "AUTO"
                started = None
                for frame in box.decode(stream):
                    if self._stop.is_set():
                        return
                    made = video_picture(frame, stream, self.tall)
                    at = float(frame.time or 0.0)
                    if started is None:
                        started = time.monotonic() - at
                    wait = started + at - time.monotonic()
                    if wait > 0 and self._stop.wait(min(wait, 1.0)):
                        return
                    self.latest = made
                    self.count += 1
        except Exception as exc:  # noqa: BLE001 (gone, not a video...)
            log.info("alert video not played (%s)", type(exc).__name__)

    def stop(self) -> None:
        self._stop.set()


_FIRSTS: OrderedDict[tuple, np.ndarray] = OrderedDict()  # (path, tall, file time) -> its first picture
FIRSTS_KEPT = 4


def first_picture(path: str, tall: int) -> np.ndarray:
    """The first picture of a GIF, image or video, `tall` pixels high (the Preview's). Kept (the newest few), so
    the Preview drawn again as a setting changes doesn't read the file again (Dew, 0.6.1: 481 ms each time)."""
    import os

    try:
        key = (path, tall, os.stat(path).st_mtime_ns)
    except OSError:
        key = None
    if key is not None and key in _FIRSTS:
        _FIRSTS.move_to_end(key)
        return _FIRSTS[key]
    made = _first_picture(path, tall)
    if key is not None:
        _FIRSTS[key] = made
        while len(_FIRSTS) > FIRSTS_KEPT:
            _FIRSTS.popitem(last=False)
    return made


def _first_picture(path: str, tall: int) -> np.ndarray:
    if not is_video(path):  # the first frame only: reading a long GIF's every frame was most of the 481 ms
        from PIL import Image

        with Image.open(path) as image:
            rgba = upright(image).convert("RGBA")
            w = max(1, round(rgba.width * tall / max(1, rgba.height)))
            return premultiplied_bgra(np.asarray(rgba.resize((w, tall), Image.Resampling.LANCZOS), dtype=np.uint8))
    import av

    with av.open(path) as box:
        stream = next(s for s in box.streams if s.type == "video")
        for frame in box.decode(stream):
            return video_picture(frame, stream, tall)
    raise ValueError("no picture in it")


def as_image(pixels: np.ndarray):
    """Premultiplied BGRA pixels as a QImage of their own."""
    from PySide6.QtGui import QImage

    h, w = pixels.shape[:2]
    data = np.ascontiguousarray(pixels)
    return QImage(data.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()


def over(under: np.ndarray, top: np.ndarray, x: int, y: int) -> None:
    """Premultiplied `top` drawn onto `under` at x, y (cut to fit), in place."""
    h, w = under.shape[:2]
    th, tw = top.shape[:2]
    x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + tw), min(h, y + th)
    if x1 <= x0 or y1 <= y0:
        return
    part = top[y0 - y:y1 - y, x0 - x:x1 - x]
    region = under[y0:y1, x0:x1]
    keep = 255 - part[..., 3:4].astype(np.uint16)
    region[...] = (part + (region.astype(np.uint16) * keep + 127) // 255).astype(np.uint8)


def at_detail(picture: np.ndarray | None, k: float) -> np.ndarray | None:
    """The picture at the card's pixels per unit: a card drawn sharper for a big canvas (or smaller for a small one)
    had its picture left at one pixel a unit, so it came out smaller (or bigger) than Picture Size said."""
    if picture is None or abs(k - 1) < 0.01:
        return picture
    from PIL import Image

    h, w = picture.shape[:2]
    size = (max(1, round(w * k)), max(1, round(h * k)))
    # RGBa: colours already multiplied by alpha, resized as they are (the order of the channels doesn't matter)
    return np.asarray(Image.frombuffer("RGBa", (w, h), np.ascontiguousarray(picture), "raw", "RGBa", 0, 1).resize(
        size, Image.Resampling.BILINEAR), dtype=np.uint8)


def with_picture(card: np.ndarray, picture: np.ndarray | None, text_at: str) -> np.ndarray:
    """The picture with the card's words on it: the card at its top, middle or bottom, both centred."""
    if picture is None:
        return card
    ch, cw = card.shape[:2]
    ph, pw = picture.shape[:2]
    w, h = max(cw, pw), max(ch, ph)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[(h - ph) // 2:(h - ph) // 2 + ph, (w - pw) // 2:(w - pw) // 2 + pw] = picture
    y = 0 if text_at == "top" else (h - ch) // 2 if text_at == "middle" else h - ch
    over(out, card, (w - cw) // 2, y)
    return out


# The queue and the card --------------------------------------------------------------------------------------

@dataclass
class Showing:
    event: StreamEvent
    since: float = 0.0  # time.monotonic() it came on screen (0: waiting)
    sound: str = ""
    media: str = ""  # its picture: a GIF, an image or a video ("": the card alone)
    player: Any = None  # the video playing while it shows (VideoPlayer)
    sounded: bool = False  # its sound has started (or came too late to)
    sound_ends: float = 0.0  # seconds after `since` its sound is over (0: none playing)
    made_up: bool = False  # a preview: the next one picked takes its place
    box: tuple[int, int] | None = None  # how big it will show (alert_box, worked out on a helper), for its places
    asked: tuple | None = None  # what `box` was worked out for
    extra: list[str] = field(default_factory=list)
    partner: dict | None = None  # (plan part 5) the viewer's partner critter (partner_of), looked up once
    partnered: bool = False
    heard: float = 0.0  # time.monotonic() its event came in
    effect: str = ""  # (user 2026-12-31) its celebration over the whole canvas (core/alert_effects.py), "" none


_WALLS: weakref.WeakSet = weakref.WeakSet()  # the Alerts leaves on air
_PAUSED = [False]
ANSWER_S = 0.25  # a plugin's reward: its plugin has kept or refunded the redeem by then (each hears it in turn)


def _heard(event: StreamEvent) -> None:
    """Every stream event, on the UI thread: each Alerts leaf on air queues it (not one by an Ignore List account)."""
    if not event.test and community.ignored_event(event):
        return
    for wall in list(_WALLS):
        wall.offer(event)


EVENTS.listen(_heard)

_HELLOS: dict[str, Any] = {"version": -1, "seen_at": None, "day": "", "greeted": set()}
HELLO_SAY_MOST = 120  # letters of their first line kept for the card


def hellos(live: bool) -> list[StreamEvent]:
    """(plan part 5) Partner Hellos: each viewer's first chat line of the day, while live for viewers, when they have
    a partner critter. A plain look at the chat feed when it moved (render thread); nothing while chat is quiet."""
    from sprigcast.chat.feed import FEED

    if FEED.version == _HELLOS["version"]:
        return []
    _HELLOS["version"], lines = FEED.snapshot()
    if _HELLOS["seen_at"] is None:  # what chat said before Alerts came on air brings no hellos now
        _HELLOS["seen_at"] = max((line.at for line in lines), default=0.0)
        return []
    day = time.strftime("%Y-%m-%d")
    if day != _HELLOS["day"]:
        _HELLOS["day"], _HELLOS["greeted"] = day, set()
    out, newest = [], _HELLOS["seen_at"]
    for line in lines:
        if line.at <= _HELLOS["seen_at"]:
            continue
        newest = max(newest, line.at)
        m = line.message
        if not live or m.notice or not m.user or getattr(m, "ignored", "") or "broadcaster" in (m.badges or ()):
            continue
        place = m.platform or "twitch"
        key = f"{place}:{m.user_id or m.user.lower()}"
        if key in _HELLOS["greeted"]:
            continue
        event = StreamEvent(kind=HELLO, platform=place, user=m.user, user_id=m.user_id, text=m.text[:HELLO_SAY_MOST],
                            picture=getattr(m, "picture", "") or "")
        if partner_of(event) is None:  # no partner (yet: a !starter today still gets its hello on their next line)
            continue
        _HELLOS["greeted"].add(key)
        out.append(event)
    _HELLOS["seen_at"] = newest
    return out




def tag_of(event: StreamEvent) -> tuple[str, str]:
    """(user 2026-12-06, plugin looks redesign) the card's top line and chip: what it is, and where from."""
    place = event.platform or "twitch"
    return ALERT_NAMES.get(place, {}).get(event.kind, ""), PLACE_NAMES.get(place, "")


def partner_art(place: str, name: str) -> str:
    """(user 2026-12-24 "if a critter is not chosen then continue ... without them") the viewer's own partner critter
    (the starter they picked, partners.py), as its picture file; "" when they have none, and the card then shows no
    critter at all (never a random one)."""
    if not name:
        return ""
    try:
        from sprigcast import partners, plugin_store

        critter = partners.critter_by_name(place or "twitch", name)
    except Exception:  # noqa: BLE001 (no partner data: no critter)
        return ""
    if not critter:
        return ""
    path = plugin_store.STORE_DIR / "assets" / "critters" / f"{critter}.webp"
    return str(path) if path.is_file() else ""


def paint_fitted(big: str, small: str, settings: dict[str, Any], detail: float = 1.0, eyebrow: str = "",
                 chip: str = ""):
    look = card_look(settings)
    if family.alert_wanted(look):  # (173) the mockup's card: name on its own line, what they did under it, their message
        name, rest = family.split_name(big)
        accent = PLACE_COLOURS.get(chip, family.TWITCH)
        place = next((k for k, v in PLACE_NAMES.items() if v == chip), "twitch")
        art = partner_art(place, name)
        card = family.Card(600, 240, accent, eyebrow or "Alert", ((chip, ""),) if chip else (),
                           ("art", art) if art else (),
                           family.marked(name) if name else big, small=rest,
                           foot=("quote", f"\u201c{small}\u201d") if small else ())
        return family.paint(card, look, H, detail)
    shown = cards.Words(big, small, eyebrow=eyebrow, chip=chip, chip_colour=PLACE_COLOURS.get(chip, ""))
    return cards.paint(cards.house(shown, look, 22, 44), shown, detail=detail, look=look)  # one box size (user 2026-12-08)


# The alert card (user OK 2026-12-08 "both looks really good", mockup https://claude.ai/artifact/LutrhTTyWLa5AKSAn9jfaG):
# a colour per kind (the same on every place; the pill says the place), the top line, the critter, the name, what
# they did, a big number, their message and the time left. Own Look colours still win when picked; the old untouched
# purple (every alert's saved own look on the user's PC) counts as not picked.
HELLO_LINE = "Stopped by with their partner"
KIND_COLOURS = {"follow": family.LEAF, "sub": family.TWITCH, "resub": "#c39bff", "gift": family.GOLD,
                "cheer": family.SKY, "raid": family.CORAL, "redeem": "#3fd6c6", "share": "#8fd3ff",
                "likes": "#ff8fb1", HELLO: "#9be37a", HYPE: "#ff7ac6", MINE: family.GOLD}
OLD_PURPLE = ("", "#a970ff", "#a970ffff")
TOPS = {"twitch": {"follow": "New Follower", "sub": "New Sub", "resub": "Resub", "gift": "Gifted Subs", "cheer": "Bits",
                   "raid": "New Raid", "redeem": "Redeemed", HELLO: "Partner Hello", HYPE: "Hype Train"},
        "youtube": {"follow": "New Subscriber", "sub": "New Member", "resub": "Member Milestone",
                    "gift": "Gifted Members", "cheer": "Super Chat", HELLO: "Partner Hello"},
        "kick": {"follow": "New Follower", "sub": "New Sub", "resub": "Resub", "gift": "Gifted Subs", "cheer": "Kicks",
                 "redeem": "Redeemed", HELLO: "Partner Hello"},
        "tiktok": {"follow": "New Follower", "sub": "New Sub", "resub": "Resub", "cheer": "Gift", "share": "Shared",
                   "likes": "Likes", HELLO: "Partner Hello"}}
LINES = {"twitch": {"follow": "Just followed. Welcome to the canopy!", "sub": "Subscribed", "resub": "Subscribed again",
                    "gift": "Gifted subs to the community", "cheer": "Cheered Bits",
                    "raid": "Is raiding with their whole crew!", "redeem": "{reward}", HELLO: HELLO_LINE,
                    HYPE: "Just left the station. All aboard!"},
         "youtube": {"follow": "Subscribed on YouTube", "sub": "Joined as a member", "resub": "Has been a member a while",
                     "gift": "Gifted memberships to chat", "cheer": "Sent a Super Chat", HELLO: HELLO_LINE},
         "kick": {"follow": "Just followed. Welcome to the canopy!", "sub": "Subscribed on Kick",
                  "resub": "Subscribed again", "gift": "Gifted subs to the community", "cheer": "Sent Kicks",
                  "redeem": "{reward}", HELLO: HELLO_LINE},
         "tiktok": {"follow": "Just followed. Welcome to the canopy!", "sub": "Subscribed on TikTok",
                    "resub": "Subscribed again", "cheer": "Sent {reward}", "share": "Shared your LIVE",
                    "likes": "Tapped your LIVE past a milestone", HELLO: HELLO_LINE}}
BIG = {"raid": (50, "Big Raid"), "gift": (10, "Gift Bomb"), "cheer": (1000, "Big Cheer")}  # a big moment: from N
# (user 2026-12-24 "starts with the picture medallion then animates out to show the card and if there is a message
# it animates like a slide down after", "animation is perfect") the medal pops in, the bar grows out of it, then
# the message slides down: seconds from the alert's start
ENTER_S = 1.35
POP_S, GROW_S, DROP_S = (0.0, 0.35), (0.3, 0.8), (0.95, 1.35)
ENTER_STEPS, LINE_STEPS = 27, 24  # pictures painted for each: a few dozen an alert, never one a frame


def entrance(enter: float) -> tuple[float, float, float]:
    """(pop, grow, drop), each 0..1, for an alert `enter` (0..1) of the way through its entrance."""
    at = max(0.0, min(1.0, enter)) * ENTER_S

    def part(span: tuple[float, float]) -> float:
        return max(0.0, min(1.0, (at - span[0]) / (span[1] - span[0])))

    pop = part(POP_S) - 1
    c1 = 1.70158  # the pop overshoots a little and settles (ease out back)
    out = 1 - (1 - part(GROW_S)) ** 3, 1 - (1 - part(DROP_S)) ** 3
    return (1 + (c1 + 1) * pop ** 3 + c1 * pop ** 2, *out)


CHEER_FPS = 12  # (plan part 5, user 2026-12-25) the viewer's partner cheers in the medal as their alert comes in
CHEER_S = 2.7  # ...two rounds of its cheer (16 pictures each), then it stands as its picture for the rest
CHEER_TALL = 0.8  # the cheering critter's height, of the medal's width (its feet at the medal's edge, room for its hops)
CHEER_SIDE = 150  # the medal's picture, box units (medal_card's radius at the alert's height, and a little more)


def partner_of(event: StreamEvent) -> dict[str, Any] | None:
    """(plan part 5) the viewer's partner for their alert, partners.cheer(): {"critter", "move", "level", "touch"};
    None when they have none, and the card shows no critter (never a random one)."""
    if not event.user:
        return None
    try:
        from sprigcast import partners

        place = event.platform or "twitch"
        got = partners.cheer(f"{place}:{event.user_id}") if event.user_id else None
        if got is None:  # (a platform that sent no id)
            key = partners.key_by_name(place, event.user)
            got = partners.cheer(key) if key else None
        return got
    except Exception:  # noqa: BLE001 (no partner data: no critter)
        log.debug("alerts: partner not read", exc_info=True)
        return None


def cheer_picture(critter: str, frame: int, side: int):
    """One picture of the partner's cheer as a square picture `side` pixels wide, its feet low in the middle (the
    medal's crop shows the square whole). None when the critter has no rig: its still picture stays."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter

    from sprigcast import critter_rig

    name, glimmer = critter.removesuffix("-glimmer"), critter.endswith("-glimmer")
    strip = critter_rig.strip(name, glimmer, max(24, round(side * CHEER_TALL)), True, "cheer", brief=True)
    if strip is None:
        return None
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    x, y, w, h = strip.crop(frame)
    k = strip.grow
    p.drawImage(QRectF(side / 2 - strip.ax * k, side * 0.98 - strip.ay * k, w * k, h * k), strip.image,
                QRectF(x, y, w, h))
    p.end()
    return image


def alert_card(event: StreamEvent, settings: dict[str, Any], left: float = 1.0, enter: float = 1.0):
    """The family alert card (family.Alert) for one event in these settings (event_settings already applied)."""
    place = event.platform or "twitch"
    kind = event.kind
    own = str(settings.get(place_key(place, kind, "accent_color")) or "").lower() if settings.get(
        place_key(place, kind, "own_look")) else ""
    accent = own if own not in OLD_PURPLE else KIND_COLOURS.get(kind, family.TWITCH)
    name = name_on(event)
    custom = str(settings.get(place_key(place, kind, "text")) or "")
    if custom and custom not in (_word(place, kind), WORDS.get(kind, "")):  # (left as it came: the new line)  # their own words: what follows the name
        line = family.split_name(words(event, settings, mark=True)[0])[1]
    else:
        line = LINES.get(place, {}).get(kind, "").format(reward=event.reward or ("a gift" if place == "tiktok"
                                                                                  else "a reward"))
    if kind == MINE and custom in ("", WORDS[MINE]):
        line = f"{event.user} started it" if event.user else ""
    if kind == HELLO and line == HELLO_LINE:  # "Stopped by with Mosslow"
        partner = partner_of(event)
        if partner:
            line = f"Stopped by with {partner['critter'].removesuffix('-glimmer').title()}"
    money = str(getattr(event, "money", "") or "")
    amount = int(event.amount or 0)
    num, unit = "", ""
    if kind == "sub" and place == "twitch":
        num, unit = ("Prime" if event.tier == "prime" else f"T{event.tier or 1}"), "Tier"
    elif kind == "sub" and place == "kick":
        num, unit = "1", "Month"
    elif kind == "resub" and amount:
        num, unit = f"{amount:,}", "Month" if amount == 1 else "Months"
    elif kind == "gift" and amount:
        num, unit = f"{amount:,}", "Gift" if amount == 1 else "Gifts"
    elif kind == "cheer":
        if place == "twitch":
            num, unit = f"{amount:,}", "Bits"
        elif place == "kick":
            num, unit = (money.split()[0] if money else f"{amount:,}"), "Kicks"
        elif place == "tiktok":
            num, unit = f"{amount:,}", "Coin" if amount == 1 else "Coins"
        else:
            num, unit = (money or f"{amount:,}"), "Amount"
    elif kind == "raid":
        num, unit = f"{amount:,}", "Raider" if amount == 1 else "Raiders"
    elif kind == "redeem" and amount:
        num, unit = f"{amount:,}", "Points"
    elif kind == "likes" and amount:
        num, unit = f"{amount:,}", "Likes"
    flag = ""
    if kind in BIG and (place == "twitch" or kind != "cheer") and amount >= BIG[kind][0]:
        flag = BIG[kind][1]
    burst = {"sub": "star", "resub": "star", "gift": "star", "cheer": "fly", "redeem": "fly"}.get(kind, "leaf")
    return family.Alert(accent, TOPS.get(place, {}).get(kind, "Alert"),
                        "" if kind == MINE and not event.platform else PLACE_NAMES.get(place, ""),
                        family.PLATFORM.get(place, family.TWITCH), partner_art(place, name), name, line, num, unit,
                        sub_words(event, settings)[:SAY_MOST], left, enter, burst, flag, avatars.ready(event))


def paint_alert(event: StreamEvent, settings: dict[str, Any], detail: float = 1.0, left: float = 1.0,
                enter: float = 1.0, cheer: int = -1, partner: dict[str, Any] | None = None):
    """The alert's card: the family card in Night Canopy, Village Post and Pixel; the old words card in other looks."""
    look = card_look(settings)
    if family.alert_wanted(look):
        # (user 2026-12-09) the glass card like every other: their picture, name, what they did, and the place
        from sprigcast.core.people_card import Person, paint_spotlight

        a = alert_card(event, settings, left, enter)
        line = a.line + (f" · {a.num} {a.unit}" if a.num else "")
        from sprigcast.core import medal_card

        medal = medal_card.wanted(look)  # (user 2026-12-24) their own words hang under the bar, not in its line
        if a.say and not medal:
            line = f"{line} · “{a.say}”" if line else f"“{a.say}”"
        shown = cards.Words(cards.marked(a.name), eyebrow=a.flag or a.top, chip=a.place)
        # (user 2026-12-24 "users with no critters show profile picture, when they have neither then the letter of
        # there username is fine") their partner critter, else their profile picture, else the letter disc
        picture, tag, touch, crowned = a.art or a.photo or None, "", "", False
        if partner and not a.art:  # (found by their id where their name wasn't)
            from sprigcast import plugin_store

            still = plugin_store.STORE_DIR / "assets" / "critters" / f"{partner['critter']}.webp"
            a = replace(a, art=str(still) if still.is_file() else "")
            picture = a.art or picture
        if partner and a.art:  # (plan part 5) their partner cheers in the medal, its level on a chip at its foot
            if cheer >= 0:
                picture = cheer_picture(partner["critter"], cheer, round(CHEER_SIDE * detail)) or picture
            tag = f"Lv {partner['level']}" if partner.get("level") else ""
            touch = str(partner.get("touch") or "")
            crowned = touch == "crown"  # (the 50-stream bond touch: the crown Fan Crown wears)
        return paint_spotlight(W, shown, Person(a.name, picture, crown=crowned, tag=tag, touch=touch), line, look,
                               detail, height=H,
                               wrap=WRAP_LINES, quote=a.say if medal else "",  # (user 2026-12-10) never cut
                               **dict(zip(("pop", "grow", "drop"), entrance(enter))))
    big, small = words(event, settings, mark=True)
    return paint_fitted(big, small, settings, detail, *tag_of(event))


# The pop-up (user 2026-12-06 "tab at the top, with the ones that are registered and when you select it shows the
# others then sound and style is a sub of the event", "look over the net to see best format", "the alerts does not
# have the custom gif, image or video"): as Streamlabs and StreamElements lay alerts out, the place, then its alert,
# then that alert's Alert | Media | Sound | Style; what all alerts share (their look, the overall volume) under All
# Alerts. An alert's Style is All Alerts' look until its "Own Look" is on.
ALERT_NAMES = {"twitch": {"follow": "Follow", "sub": "Sub", "resub": "Resub", "gift": "Gift", "cheer": "Bits",
                          "raid": "Raid", "redeem": "Points", HELLO: "Partner Hello", HYPE: "Hype Train"},
               "youtube": {"follow": "Subscriber", "sub": "Member", "resub": "Milestone", "gift": "Gift",
                           "cheer": "Super Chat", HELLO: "Partner Hello"},
               "kick": {"follow": "Follow", "sub": "Sub", "resub": "Resub", "gift": "Gift", "cheer": "Kicks",
                        "redeem": "Points", HELLO: "Partner Hello"},
               "tiktok": {"follow": "Follow", "sub": "Sub", "resub": "Resub", "cheer": "Gift", "share": "Share",
                          "likes": "Likes", HELLO: "Partner Hello"}}
_ALL = [(p, k) for p, ks in PLACE_KINDS.items() for k in ks]
_EXTRA = {"cheer": ("min_bits",), "raid": ("min_raid",)}
OWN_LOOK = ("text_color", "card_color", "accent_color")
LOOK_DEFAULTS = {"text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#a970ff"}
# (user 2026-12-22 "alerts does not adjust when changed") the alert Build's canvas shows, "twitch:follow": the last one
# whose tab was open in the settings or that Preview showed. It was always the Resub alert, whichever was changed.
SHOWN = "shown_alert"
PER_ALERT = ("text_at", "media_size")  # an alert's own picture place and size (All Alerts had one each before)
# (user 2026-12-20) an alert's stage: its layout, scene, words' style and motion
STAGE_PARTS = ("layout", "text_place", "picture_x", "picture_y", "text_x", "text_y", "scene", "comes", "text_style", "text_font",
               "text_fill_color", "text_edge_color", "text_edge_size", "text_shadow_color", "text_shadow_size",
               "text_shadow_soft", "text_size", "text_anim", "text_delay", "sub_font", "sub_fill_color", "sub_edge_color",
               "sub_size", "sub_match", "sub_edge_size", "sub_shadow_color", "sub_shadow_size", "sub_shadow_soft",
               "effect", "effect_sound")
SUB_OWN = ("sub_edge_size", "sub_shadow_color", "sub_shadow_size", "sub_shadow_soft")  # with Match Outline and Shadow off
STAGE_DEFAULTS = {"layout": "over", "text_place": "middle", "picture_x": 50, "picture_y": 50, "text_x": 50, "text_y": 50, "scene": "",
                  "comes": "fade", "text_style": "", "text_font": "", "text_fill_color": "", "text_edge_color": "",
                  "text_edge_size": 100, "text_shadow_color": "", "text_shadow_size": 0, "text_shadow_soft": 4,
                  "text_size": 100, "text_anim": "pop", "text_delay": 0.0, "sub_font": "", "sub_fill_color": "",
                  "sub_edge_color": "", "sub_size": 100, "sub_match": True, "sub_edge_size": 100,
                  "sub_shadow_color": "", "sub_shadow_size": 0, "sub_shadow_soft": 4, "effect": "",
                  "effect_sound": True}
STAGE_LABELS = {"layout": "Layout", "text_place": "Words At", "picture_x": "Picture X", "picture_y": "Picture Y", "text_x": "Text X",
                "text_y": "Text Y", "scene": "Moving Scene", "comes": "Comes In", "text_style": "Text Style",
                "text_font": "Font", "text_fill_color": "Text Color", "text_edge_color": "Outline Color",
                "text_edge_size": "Outline Size", "text_shadow_color": "Shadow Color",
                "text_shadow_size": "Shadow Distance", "text_shadow_soft": "Shadow Softness",
                "text_size": "Text Size",
                "text_anim": "Text Animation", "text_delay": "Text Delay", "sub_font": "Font",
                "sub_fill_color": "Text Color", "sub_edge_color": "Outline Color", "sub_size": "Text Size",
                "sub_match": "Match Outline and Shadow", "sub_edge_size": "Outline Size", "sub_shadow_color": "Shadow Color",
                "sub_shadow_size": "Shadow Distance", "sub_shadow_soft": "Shadow Softness", "effect": "Effect",
                "effect_sound": "Effect Sound"}
# (X and Y: small boxes, 0-100). Outline Size: % of the Text Style's own outline, 0 = none
STAGE_RANGES = {"text_size": (50, 200, 10, "%"), "text_edge_size": (0, alert_stage.EDGE_MOST, 10, "%"),
                "text_shadow_size": (0, alert_stage.SHADOW_MOST, 1, "px"),
                "text_shadow_soft": (0, alert_stage.SOFT_MOST, 1, "px"), "text_delay": (0, 5, 0.5, "s"),
                "sub_size": (50, 200, 10, "%"), "sub_edge_size": (0, alert_stage.EDGE_MOST, 10, "%"),
                "sub_shadow_size": (0, alert_stage.SHADOW_MOST, 1, "px"),
                "sub_shadow_soft": (0, alert_stage.SOFT_MOST, 1, "px")}
STAGE_CHOICES = {"layout": alert_stage.LAYOUTS, "text_place": TEXT_AT, "scene": alert_stage.SCENE_NAMES, "comes": alert_stage.COMES,
                 "text_style": alert_stage.TEXT_STYLE_NAMES, "text_font": alert_stage.FONTS,
                 "text_anim": alert_stage.TEXT_ANIMS, "sub_font": (("", "Same as Message"), *alert_stage.FONTS[1:]),
                 "effect": alert_effects.EFFECT_NAMES}
PER_ALERT = PER_ALERT + STAGE_PARTS
# Every setting one version (or one of My Alerts) has of its own, with what a new alert of your own starts from
VERSION_PARTS = {"text": "", "sub_text": SUB_WORDS, "sound": "", "volume": 100, "media": "", "show_for": 6,
                 "text_at": "bottom", "media_size": 360, **STAGE_DEFAULTS, "own_look": False, **LOOK_DEFAULTS}
MINE_PARTS = {**VERSION_PARTS, "text": WORDS[MINE], "show_for": 0}


def _card(p: str, k: str) -> str:
    return f"{PLACE_NAMES[p]} {ALERT_NAMES[p][k]}"


CARDS = (*((_card(p, k), (place_key(p, k, "text"), place_key(p, k, "sub_text"), *(_EXTRA.get(k, ()) if p == "twitch" else ()))) for p, k in _ALL),
         *((f"{_card(p, k)} Media", (place_key(p, k, "media"), place_key(p, k, "layout"), place_key(p, k, "text_place"),
                                     place_key(p, k, "text_at"),
                                     place_key(p, k, "media_size"), place_key(p, k, "picture_x"),
                                     place_key(p, k, "picture_y"), place_key(p, k, "text_x"),
                                     place_key(p, k, "text_y"))) for p, k in _ALL),
         *((f"{_card(p, k)} Motion", tuple(place_key(p, k, part) for part in
                                           ("scene", "comes", "text_anim", "text_delay"))) for p, k in _ALL),
         *((f"{_card(p, k)} Text", tuple(place_key(p, k, part) for part in
                                         ("text_style", "text_font", "text_fill_color", "text_edge_color",
                                          "text_edge_size", "text_size")))
           for p, k in _ALL),
         *((f"{_card(p, k)} Shadow", tuple(place_key(p, k, part) for part in
                                           ("text_shadow_color", "text_shadow_size", "text_shadow_soft")))
           for p, k in _ALL),
         *((f"{_card(p, k)} Sub Message", tuple(place_key(p, k, part) for part in
                                                ("sub_font", "sub_fill_color", "sub_edge_color", "sub_size", "sub_match",
                                                 *SUB_OWN))) for p, k in _ALL),
         *((f"Exact Bits {n}", tuple(exact_key(n, part) for part in EXACT_PARTS)) for n in range(1, EXACT_SLOTS + 1)),
         *((f"{_card(p, k)} Sound", (place_key(p, k, "sound"), place_key(p, k, "volume"), place_key(p, k, "effect"),
                                     place_key(p, k, "effect_sound"))) for p, k in _ALL),
         *((f"{_card(p, k)} Style", tuple(place_key(p, k, part) for part in OWN_LOOK)) for p, k in _ALL),
         ("Sound", ("sound_level",)), ("Queue", community.WAIT_KEYS))
def _alert_tabs(p: str, k: str) -> tuple:
    card = _card(p, k)
    # Text holds two pills of its own: the words' look, and their shadow (7 top pills didn't fit 500 px)
    parts = (card, f"{card} Media", f"{card} Motion", ("Text", (f"{card} Text", f"{card} Shadow", f"{card} Sub Message")),
             f"{card} Sound", f"{card} Style")
    if p == "twitch" and k == "cheer":  # Exact Bits: a pill of its own, its slots as pills under it
        parts += (("Exact Bits", tuple(f"Exact Bits {n}" for n in range(1, EXACT_SLOTS + 1))),)
    return parts


TABS = (*((PLACE_NAMES[p], tuple((ALERT_NAMES[p][k], _alert_tabs(p, k)) for k in ks))
          for p, ks in PLACE_KINDS.items()),
        ("All Alerts", ("Sound", "Queue", "Looks", "Before and After", "Colors", "Text and Shape", "Style Rules")))
# (0.8 flat, Petal pc-08 set 14, user "good") one list of alerts instead of four rows of tabs (app/alert_list.py):
# each place's alerts with their on/off, the picked one's cards under four bars, the rest under All Alerts.
LOOK_CARDS = (" Text", " Shadow", " Sub Message", " Style")  # Fonts and Colors: what Copy Look to All Alerts copies


def _listed(p: str, k: str) -> tuple:
    card = _card(p, k)
    bars = [("Picture", (f"{card} Media",), False), ("Words", (card,), False),
            ("Sound and Motion", (f"{card} Sound", f"{card} Motion"), False),
            ("Fonts and Colors", tuple(card + part for part in LOOK_CARDS), True)]
    if p == "twitch" and k == "cheer":
        bars.append(("Exact Bits", tuple(f"Exact Bits {n}" for n in range(1, EXACT_SLOTS + 1)), True))
    return ALERT_NAMES[p][k], place_key(p, k, "on"), f"{p}:{k}", tuple(bars)


LISTED = (("", (("All Alerts", "", "", (("Volume and Queue", ("Sound", "Queue"), False), *(
              (name, (name,), False) for name in ("Looks", "Before and After", "Colors", "Text and Shape",
                                                  "Style Rules")))),)),
          *((PLACE_NAMES[p], tuple(_listed(p, k) for k in ks)) for p, ks in PLACE_KINDS.items()))
TAB_NAMES = {f"{_card(p, k)}{part}": name for p, k in _ALL
             for part, name in (("", "Alert"), (" Media", "Media"), (" Motion", "Motion"), (" Text", "Big Message"),
                                (" Shadow", "Shadow"), (" Sub Message", "Sub Message"), (" Sound", "Sound"),
                                (" Style", "Style"))}
TAB_SAMPLES = {f"Exact Bits {n}": f"twitch:cheer:#{n}" for n in range(1, EXACT_SLOTS + 1)}
TAB_NAMES.update({f"Exact Bits {n}": f"Amount {n}" for n in range(1, EXACT_SLOTS + 1)})
CARD_SWITCHES = {**{_card(p, k): place_key(p, k, "on") for p, k in _ALL},
                 **{f"{_card(p, k)} Style": place_key(p, k, "own_look") for p, k in _ALL}}
LABELS = {**{place_key(p, k, "text"): "Big Message" for p, k in _ALL},
          **{place_key(p, k, "sub_text"): "Sub Message" for p, k in _ALL}, **{place_key(p, k, "sound"): "Sound" for p, k in _ALL},
          **{place_key(p, k, "media"): "GIF, Picture or Video" for p, k in _ALL},
          **{place_key(p, k, "text_at"): "Words At" for p, k in _ALL},
          **{place_key(p, k, "media_size"): "Picture Size" for p, k in _ALL},
          **{place_key(p, k, part): STAGE_LABELS[part] for p, k in _ALL for part in STAGE_PARTS},
          **{exact_key(n, part): {"amount": "Exact Bits", "text": "Words", "media": "GIF, Picture or Video",
                                  "sound": "Sound", "scene": "Moving Scene"}[part]
             for n in range(1, EXACT_SLOTS + 1) for part in EXACT_PARTS},
          **{place_key(p, k, "volume"): "Volume" for p, k in _ALL},
          **{place_key(p, k, part): part.replace("_color", "").title() for p, k in _ALL for part in OWN_LOOK},
          "min_bits": "Fewest Bits", "min_raid": "Fewest Raiders", "sound_level": "All Alerts Volume",
          **community.WAIT_LABELS}
SHOWS_WHEN = {**{place_key(p, k, part): (place_key(p, k, "on"), (True,)) for p, k in _ALL for part in ("text", "sub_text")},
              **{place_key(p, k, part): (place_key(p, k, "sub_match"), (False,)) for p, k in _ALL for part in SUB_OWN},
              **{place_key(p, k, part): (place_key(p, k, "own_look"), (True,)) for p, k in _ALL for part in OWN_LOOK},
              **{place_key(p, k, part): (place_key(p, k, "media"), None) for p, k in _ALL
                 for part in ("media_size", "layout")},
              **{place_key(p, k, "text_at"): (place_key(p, k, "layout"), ("card",)) for p, k in _ALL},
              **{place_key(p, k, "text_place"): (place_key(p, k, "layout"), ("over",)) for p, k in _ALL},
              **{place_key(p, k, part): (place_key(p, k, "layout"), ("manual",)) for p, k in _ALL
                 for part in ("picture_x", "picture_y", "text_x", "text_y")},
              **{exact_key(n, part): (exact_key(n, "amount"), None) for n in range(1, EXACT_SLOTS + 1)
                 for part in EXACT_PARTS if part != "amount"},
              **{place_key(p, k, "effect_sound"): (place_key(p, k, "effect"), None) for p, k in _ALL},
              "min_bits": ("cheer_on", (True,)), "min_raid": ("raid_on", (True,))}


# (user 2026-12-20) "custom for bits so i can add one universal alert for bits but i can also add custom like a 69 bit,
# or 67 bit when that is cheered it shows a specific alert": Exact Bits slots on Twitch's Bits alert. A cheer of
# exactly that many bits gets the slot's words, picture, sound and scene (an empty one keeps the Bits alert's).
# Since 2026-12-29 they are versions (core/alert_versions.py), and every alert can have them.
def made_event(simulation: str, settings: dict[str, Any]) -> StreamEvent:
    """The made-up event of a Preview pick: "twitch:follow" (the everyday alert), "twitch:cheer:#<version's id>" for
    one of its versions, "mine:<id>" for one of My Alerts."""
    from sprigcast.events import SIMULATED_USER, simulated

    pick, _, which = str(simulation or "").partition(":#")
    if pick.startswith(MINE + ":"):
        row = alert_versions.find(settings, pick[len(MINE) + 1:])
        if row is None:
            raise ValueError("no such alert")
        return mine_event(row, SIMULATED_USER, test=True)
    event = simulated(pick)
    if which.isdigit() and int(which) <= EXACT_SLOTS:  # (the old Exact Bits slots)
        which = f"bits{which}"
    rows = alert_versions.versions(settings, event.platform, event.kind)
    return alert_versions.sample_event(event, next((r for r in rows if r["id"] == which), None))


def mine_event(row: dict[str, Any], user: str = "", platform: str = "", user_id: str = "", text: str = "",
               picture: str = "", test: bool = False) -> StreamEvent:
    """One of My Alerts, as the event its card is drawn from (never on the event bus)."""
    return StreamEvent(kind=MINE, platform=platform, user=user, user_id=user_id, text=text[:SAY_MOST],
                       reward=str(row.get("name") or "")[:alert_versions.MOST_NAME], reward_id=str(row["id"]),
                       picture=picture, test=test, at=time.monotonic())


def with_version(settings: dict[str, Any], event: StreamEvent) -> dict[str, Any]:
    """The settings with this event's version (or its own alert) in place of the everyday alert's."""
    return alert_versions.overlay(settings, event, lambda part: place_key(event.platform, event.kind, part),
                                  MINE_PARTS)


def parts_of(settings: dict[str, Any], place: str, kind: str, row: dict[str, Any] | None = None) -> dict[str, Any]:
    """Everything one version is set to (None: the everyday alert): what Add and Duplicate copy."""
    out = {part: settings.get(place_key(place, kind, part), VERSION_PARTS[part]) for part in VERSION_PARTS}
    out["show_for"] = settings.get(place_key(place, kind, "show_for")) or settings.get("show_for", 6)
    return {**out, **((row or {}).get("set") or {})}


def stays_up(settings: dict[str, Any], event: StreamEvent) -> float:
    """Its own Stays Up, else All Alerts' Show For. (Its sound can keep it up longer: _lasts.)"""
    own = with_version(settings, event).get(place_key(event.platform, event.kind, "show_for"))
    return _n({"s": own}, "s", 6, 2, 180) if own else _n(settings, "show_for", 6, 2, 30)


def event_settings(settings: dict[str, Any], event: StreamEvent) -> dict[str, Any]:
    """The settings one alert is drawn with: its own picture place and size, and All Alerts' look unless its Own
    Look is on (then its own colours)."""
    settings = with_version(settings, event)
    out = dict(settings)
    for part in PER_ALERT:
        key = place_key(event.platform, event.kind, part)
        if key in settings:
            out[part] = settings[key]
    if settings.get(place_key(event.platform, event.kind, "own_look")):
        for part in OWN_LOOK:
            value = settings.get(place_key(event.platform, event.kind, part))
            if value:
                out[part] = value
                if part == "card_color" or part == "accent_color" and value.lower() not in OLD_PURPLE:
                    out["own_card" if part == "card_color" else "own_accent"] = value
                if part == "text_color" and value.lower() != LOOK_DEFAULTS[part] and not out.get("text_fill_color"):
                    out["text_fill_color"] = value  # big words on a picture or scene take it too
    if not staged(out, media_of(settings, event)):
        _words_look(out)
    return out


def _words_look(out: dict[str, Any]) -> None:
    """(Petal 2026-12-29 "a row must never do nothing") what an alert drawn as the card changes of the look itself:
    its own Text Style, Font, Text Size and Text Color, and its own colours (card_look puts them on)."""
    pick = alert_stage.TEXT_STYLES.get(str(out.get("text_style") or ""))
    out["own_font"] = str(out.get("text_font") or "") or (pick.font if pick else "")
    out["own_ink"] = str(out.get("text_fill_color") or "") or (pick.fill if pick else "")
    out["own_size"] = _n(out, "text_size", 100, 50, 200)


def card_look(settings: dict[str, Any]) -> style.Style:
    """All Alerts' look with what this alert has of its own on top: a season or a ready-made look has its own font and
    colours, so the settings alone would not change them."""
    look, own = cards.look_of(settings), {}
    if settings.get("own_font"):
        own.update(font=str(settings["own_font"]), font_file="", big_font="", small_font="")
    ink = style.colour(str(settings.get("own_ink") or ""))
    if ink:
        own.update(text=ink, label=ink)
    accent = style.colour(str(settings.get("own_accent") or ""))
    if accent:
        own.update(accent=accent, eyebrow=None)
    card = style.colour(str(settings.get("own_card") or ""))
    if card and str(settings.get("custom_look") or "").strip():  # (with no look picked, the card's colour is its look)
        own.update(card=card, gradient=None)
    size = _n(settings, "own_size", 100, 50, 200) / 100
    if size != 1:
        own["scale"] = min(2.0, max(0.5, look.scale * size))
    return replace(look, **own) if own else look


def media_of(settings: dict[str, Any], event: StreamEvent) -> str:
    return str(with_version(settings, event).get(place_key(event.platform, event.kind, "media")) or "")


def staged(settings: dict[str, Any], media: str) -> bool:
    """(user 2026-12-20) drawn as a stage (picture and big words, or a moving scene), not the card: a scene is
    picked, or a picture with any layout but Card on Picture. `settings`: event_settings'."""
    return str(settings.get("scene") or "") in alert_stage.SCENES or bool(
        media and str(settings.get("layout") or "over") != "card")


def stage_setup(settings: dict[str, Any]) -> alert_stage.Setup:
    """One alert's stage, from event_settings'."""
    def pick(key, options, default):
        value = str(settings.get(key) or default)
        return value if value in dict(options) else default

    return alert_stage.Setup(
        layout=pick("layout", alert_stage.LAYOUTS, "over"), scene=pick("scene", alert_stage.SCENE_NAMES, ""),
        text_style=pick("text_style", alert_stage.TEXT_STYLE_NAMES, ""),
        text_font=pick("text_font", alert_stage.FONTS, ""),
        text_fill=str(settings.get("text_fill_color") or ""), text_edge=str(settings.get("text_edge_color") or ""),
        text_size=_n(settings, "text_size", 100, 50, 200),
        text_edge_size=_n(settings, "text_edge_size", 100, 0, alert_stage.EDGE_MOST),
        text_shadow=str(settings.get("text_shadow_color") or ""),
        text_shadow_size=_n(settings, "text_shadow_size", 0, 0, alert_stage.SHADOW_MOST),
        text_shadow_soft=_n(settings, "text_shadow_soft", 4, 0, alert_stage.SOFT_MOST), text_anim=pick("text_anim", alert_stage.TEXT_ANIMS, "pop"),
        comes=pick("comes", alert_stage.COMES, "fade"), text_delay=_n(settings, "text_delay", 0, 0, 5),
        picture_x=_n(settings, "picture_x", 50, 0, 100), picture_y=_n(settings, "picture_y", 50, 0, 100),
        text_x=_n(settings, "text_x", 50, 0, 100), text_y=_n(settings, "text_y", 50, 0, 100),
        text_place=pick("text_place", TEXT_AT, "middle"), sub_font=pick("sub_font", alert_stage.FONTS, ""),
        sub_fill=str(settings.get("sub_fill_color") or ""), sub_edge=str(settings.get("sub_edge_color") or ""),
        sub_size=_n(settings, "sub_size", 100, 50, 200), sub_match=bool(settings.get("sub_match", True)),
        sub_edge_size=_n(settings, "sub_edge_size", 100, 0, alert_stage.EDGE_MOST),
        sub_shadow=str(settings.get("sub_shadow_color") or ""),
        sub_shadow_size=_n(settings, "sub_shadow_size", 0, 0, alert_stage.SHADOW_MOST),
        sub_shadow_soft=_n(settings, "sub_shadow_soft", 4, 0, alert_stage.SOFT_MOST))


def alert_box(event: StreamEvent, settings: dict[str, Any], media: str) -> tuple[int, int]:
    """How big this alert shows, in the leaf's own units (`settings`: event_settings'). Reads the picture's or
    video's first frame: for a helper."""
    size = None
    if media:
        h, w = _first_picture(media, _tall(settings)).shape[:2]
        size = (w, h)
    if staged(settings, media):
        big, small = words(event, settings)
        made, _words = alert_stage.plan(stage_setup(settings), size, big, small, stage_title(event))
        return round(made.w), round(made.h)
    return (max(W, size[0]), max(H, size[1])) if size else (W, H)


def sample_stage(event: StreamEvent, settings: dict[str, Any], media: str, detail: float = 1.0):
    """A stage as it stands once its words are in (the Preview, Build's sample)."""
    picture = None
    if media:
        try:
            picture = first_picture(media, _tall(settings))
        except Exception as exc:  # noqa: BLE001 (gone, not a picture...): the words alone
            log.info("alert picture not read (%s)", type(exc).__name__)
    big, small = words(event, settings)
    setup = stage_setup(settings)
    title = stage_title(event)
    the_plan = alert_stage.plan(setup, (picture.shape[1], picture.shape[0]) if picture is not None else None, big,
                                small, title)
    settle = setup.text_delay + alert_stage.TEXT_IN_S + 0.6
    return alert_stage.paint(setup, the_plan, picture, big, small, title, settle, settle + 10, detail)


def stage_title(event: StreamEvent) -> str:
    return TOPS.get(event.platform or "twitch", {}).get(event.kind, "")


def _tall(settings: dict[str, Any]) -> int:
    return int(_n(settings, "media_size", 360, 80, 1080))



def _editing_picture(cls, settings: dict[str, Any], detail: float):
    """(Dew, 0.6 test build 2: the plugin's sprig showed nothing in Build) its Preview sample, so the streamer sees
    where it sits while editing; nothing of it goes out (showing.EDITING is off once a stream or recording runs)."""
    return cls.sample(settings, detail)


PREVIEW_W, PREVIEW_H = 960, 540  # (an effect in the pop-up's Preview: the canvas, smaller)
EFFECT_TAIL_S = 2.5  # what's in the air when the alert goes finishes
STILL_AT = {"fireworks": 1.7, "confetti": 0.9, "sparkles": 0.45}  # the Preview's still: when each looks most itself


def effect_of(settings: dict[str, Any], event: StreamEvent) -> str:
    own = with_version(settings, event)
    effect = str(own.get(place_key(event.platform, event.kind, "effect")) or "")
    return effect if effect in alert_effects.KNOWN else ""


def with_effect(card, effect: str, t: float, lasts: float, seed: int, amount: int, shown: bool = True):
    """(user 2026-12-27 "make sure the preview actually works") the alert's card in the middle of a small canvas, its
    Effect over it as the Alert Effects sprig draws it on stream. shown False: the alert has gone, the effect ends."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter

    image = QImage(PREVIEW_W, PREVIEW_H, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if shown and card is not None and card.width() and card.height():
        k = min(PREVIEW_W * 0.62 / card.width(), PREVIEW_H * 0.5 / card.height(), 1.0)
        w, h = card.width() * k, card.height() * k
        p.drawImage(QRectF((PREVIEW_W - w) / 2, PREVIEW_H * 0.45 - h / 2, w, h), card)
    d = drawn.Drawn(PREVIEW_W, PREVIEW_H)
    alert_effects.draw(d, effect, t, PREVIEW_W, PREVIEW_H, lasts, seed, amount=amount)
    p.drawImage(0, 0, d.paint())
    p.end()
    return image


class Film:
    """An alert as it plays on stream, for the pop-up's own Preview (user 2026-12-29 "alerts preview still does not
    work": Test showed one still, silent picture): it comes in, its GIF or video moves, its sound is heard, and it
    stays as long as it will on air. It touches no leaf, queue or platform."""

    steady = True  # every picture has the same box (SampleGrab doesn't cut each one to what's drawn)

    def __init__(self, event: StreamEvent, settings: dict[str, Any]):
        own = with_version(settings, event)
        self.event, self.settings = event, event_settings(settings, event)
        self.media = media_of(settings, event)
        self._sound = str(own.get(place_key(event.platform, event.kind, "sound")) or "")
        if self.media and not self._sound and is_video(self.media):
            self._sound = self.media
        self._level = _n(own, place_key(event.platform, event.kind, "volume"), 100, 0, 200) / 100 * \
            _n(settings, "sound_level", 100, 0, 200) / 100
        self.seconds = max(stays_up(settings, event), sound_seconds(self._sound))
        self.partner = partner_of(event)
        self._tall = _tall(self.settings)
        self._first: np.ndarray | None = None  # a video's or GIF's first picture, until the rest is read
        self.player = None
        if self.media:
            try:
                self._first = first_picture(self.media, self._tall)
            except Exception as exc:  # noqa: BLE001 (gone, not a picture...): the words alone
                log.info("alert picture not read (%s)", type(exc).__name__)
                self.media = ""
        if self.media and is_video(self.media):
            self.player = VideoPlayer(self.media, self._tall)
        elif self.media:
            PICTURES.get(self.media, self._tall)
        self._stage = None
        if staged(self.settings, self.media):
            self._setup, self._title = stage_setup(self.settings), stage_title(event)
            self._words = words(event, self.settings)
            size = (self._first.shape[1], self._first.shape[0]) if self._first is not None else None
            self._stage = alert_stage.plan(self._setup, size, *self._words, self._title)
        self._box: tuple[int, int, int, int] | None = None  # the settled card on its canvas: every picture's box
        self.effect = effect_of(settings, event)
        self._effect_sound = bool(own.get(place_key(event.platform, event.kind, "effect_sound"), True))
        self.alert_seconds = self.seconds
        if self.effect:  # (the Preview plays on until the effect is over)
            self.seconds += EFFECT_TAIL_S

    def _media_at(self, t: float) -> np.ndarray | None:
        if self.player is not None:
            return self.player.latest if self.player.latest is not None else self._first
        made = PICTURES.get(self.media, self._tall) if self.media else None
        if not made:
            return self._first
        frames, seconds = made
        at = t % sum(seconds)
        for frame, s in zip(frames, seconds):
            if at < s:
                return frame
            at -= s
        return frames[-1]

    def _card(self, t: float) -> np.ndarray:
        enter = min(1.0, max(1 / ENTER_STEPS, t / ENTER_S))
        cheer = int(t * CHEER_FPS) if self.partner and t < CHEER_S else -1
        card = painted.Frame()(paint_alert(self.event, dict(self.settings), 1.0, 1 - min(1.0, t / self.seconds), enter,
                                           cheer, self.partner)).copy()
        return with_picture(card, self._media_at(t), str(self.settings.get("text_at") or "bottom"))

    def picture(self, t: float):
        t = max(0.0, min(t, self.seconds))
        if self.effect:
            return with_effect(self._alert(min(t, self.alert_seconds)), self.effect, t, self.alert_seconds, 7,
                               int(self.event.amount or 0), shown=t < self.alert_seconds)
        return self._alert(t)

    def _alert(self, t: float):
        if self._stage is not None:
            big, small = self._words
            return alert_stage.paint(self._setup, self._stage, self._media_at(t), big, small, self._title, t, self.seconds)
        if self._box is None:
            alpha = self._card(ENTER_S)[..., 3]
            rows, cols = np.flatnonzero(alpha.any(axis=1)), np.flatnonzero(alpha.any(axis=0))
            self._box = (rows[0], rows[-1] + 1, cols[0], cols[-1] + 1) if len(rows) else (0, *alpha.shape[:1], 0, alpha.shape[1])
        top, bottom, left, right = self._box
        return as_image(self._card(t)[top:bottom, left:right])

    def sound(self) -> np.ndarray | None:
        """Read on the player's thread, at the alert's own Volume and All Alerts Volume, with its Effect's sound."""
        samples = None
        if self._sound and self._level:
            samples = SOUNDS.get(self._sound)
            if samples is None:
                samples = read_sound(self._sound)
            samples = samples * self._level if samples is not None else None
        if self.effect and self._effect_sound:
            fx = alert_effects.track(self.effect, self.alert_seconds, SOUND_RATE, 7)
            if fx is not None:
                fx = fx * (_n(self.settings, "sound_level", 100, 0, 200) / 100)
                if samples is None:
                    samples = fx
                else:
                    both = np.zeros((max(len(samples), len(fx)), 2), np.float32)
                    both[:len(samples)] += samples
                    both[:len(fx)] += fx
                    samples = both
        return None if samples is None else np.clip(samples, -1.0, 1.0)

    def stop(self) -> None:
        if self.player is not None:
            self.player.stop()


@register(KIND)
class AlertsSource(Source):
    label = "Alerts"
    preview_in_column = True  # its snug card previews beside the settings, not across the top
    defaults = {**{place_key(p, k, "on"): (p, k) not in OFF_AT_FIRST for p, k in _ALL}, **{place_key(p, k, "text"): _word(p, k) for p, k in _ALL},
                **{place_key(p, k, "sub_text"): SUB_WORDS for p, k in _ALL},
                **{place_key(p, k, "media"): "" for p, k in _ALL},
                **{place_key(p, k, "text_at"): "bottom" for p, k in _ALL},
                **{place_key(p, k, "media_size"): 360 for p, k in _ALL},
                **{place_key(p, k, part): STAGE_DEFAULTS[part] for p, k in _ALL for part in STAGE_PARTS},
                **{exact_key(n, part): (0 if part == "amount" else "") for n in range(1, EXACT_SLOTS + 1)
                   for part in EXACT_PARTS},
                **{place_key(p, k, "sound"): "" for p, k in _ALL}, **{place_key(p, k, "volume"): 100 for p, k in _ALL},
                **{place_key(p, k, "own_look"): False for p, k in _ALL},
                **{place_key(p, k, part): LOOK_DEFAULTS[part] for p, k in _ALL for part in OWN_LOOK},
                "min_bits": 1, "min_raid": 1, "show_for": 6, "sound_level": 100, **community.WAIT_DEFAULTS,
                "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#a970ff", "font": "",
                "text_scale": 100, "corners": "leaf", "show_badge": False, "custom_look": ""}
    ranges = {"show_for": (2, 30, 1, "s"), "sound_level": (0, 200, 5, "%"), "min_bits": (1, 100000, 1, ""),
              "min_raid": (1, 10000, 1, ""), **community.WAIT_RANGES,
              **{place_key(p, k, "media_size"): (80, 1080, 20, "px") for p, k in _ALL},
              **{place_key(p, k, part): STAGE_RANGES[part] for p, k in _ALL for part in STAGE_RANGES},
              **{place_key(p, k, "volume"): (0, 200, 5, "%") for p, k in _ALL}}
    choices = {**{place_key(p, k, "text_at"): TEXT_AT for p, k in _ALL}, community.QUEUE_KEY: community.queue_choices,
               **{place_key(p, k, part): STAGE_CHOICES[part] for p, k in _ALL for part in STAGE_CHOICES},
               **{exact_key(n, "scene"): (("", "Same as Bits"), *alert_stage.SCENE_NAMES[1:])
                  for n in range(1, EXACT_SLOTS + 1)}}
    cards = CARDS
    tabs = TABS
    listed = None  # (its steps are set under the class; the old list page, LISTED, is left unused)
    tab_names = TAB_NAMES
    tab_samples = TAB_SAMPLES
    card_switches = CARD_SWITCHES
    labels = LABELS
    # (user 2026-12-20 "the color wheel or color picker") ..._color keys get the colour pill: its dot opens the picker;
    # left empty, the Text Style's own colour is used
    placeholders = {**{place_key(p, k, part): "Style's Color" for p, k in _ALL
                       for part in ("text_fill_color", "text_edge_color", "sub_fill_color")},
                    **{place_key(p, k, "sub_edge_color"): "Message's" for p, k in _ALL},
                    **{place_key(p, k, "sub_text"): "Empty: no small line" for p, k in _ALL},
                    **{place_key(p, k, part): "Soft Black" for p, k in _ALL
                       for part in ("text_shadow_color", "sub_shadow_color")},
                    **{place_key(p, k, part): "Look's Color" for p, k in _ALL for part in ("card_color", "accent_color")},
                    **{exact_key(n, "text"): "Empty: the Bits alert's words" for n in range(1, EXACT_SLOTS + 1)},
                    **{exact_key(n, part): "Empty: the Bits alert's" for n in range(1, EXACT_SLOTS + 1)
                       for part in ("media", "sound")}}
    place_tabs = True  # only the places you're signed in to get a tab
    canvas_pick = SHOWN  # the settings' open tab picks what Build's canvas shows
    heard = True  # (user 2026-12-22 "the sounds i added to alerts does not trigger") you hear it too, unless Monitor is off
    sleeps = True
    keeps_picture = True
    sharp = True
    own_sprig = (W, H)
    box_follows = True  # its box is each alert's own: its places keep their edge or middle (SceneCollection.keep_cards_put)
    own_sprig_corner = "top_right"
    own_sprig_height = 0.14
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """A resub's card (or the Simulate pick's) in these settings' look (the pop-up's Preview): no real alert is
        waited for."""
        from sprigcast.events import sample as made_up

        s = {**cls.defaults, **settings}
        simulation = simulation or str(s.get(SHOWN) or "")
        try:
            event = made_event(simulation, s) if simulation else made_up("resub")
        except ValueError:  # (one a later version made)
            event = made_up("resub")
        effect = effect_of(s, event)
        if effect:  # (its Effect in the Preview too, a moment in)
            card = cls.sample({**settings, **{place_key(event.platform, event.kind, "effect"): ""},
                               "versions": [{**r, "set": {**(r.get("set") or {}), "effect": ""}}
                                            for r in alert_versions.versions(s, event.platform, event.kind)]},
                              detail, simulation)
            card = as_image(card) if isinstance(card, np.ndarray) else card
            return with_effect(card, effect, STILL_AT.get(effect, 2.0), 6.0, 7, int(event.amount or 0))
        s = event_settings(s, event)
        media = media_of(s, event)
        if staged(s, media):  # (user 2026-12-20) the stage as it stands once its words are in
            return sample_stage(event, s, media, detail)
        card = paint_alert(event, s, detail, 0.6)
        if not media:
            return card
        try:
            picture = first_picture(media, int(_n(s, "media_size", 360, 80, 1080) * detail))
        except Exception as exc:  # noqa: BLE001 (gone, not a picture...): the words alone
            log.info("alert picture not read (%s)", type(exc).__name__)
            return card
        return as_image(with_picture(painted.Frame()(card).copy(), picture, str(s.get("text_at") or "bottom")))

    @classmethod
    def film(cls, settings: dict[str, Any], simulation: str) -> Film | None:
        s = {**cls.defaults, **settings}
        return Film(made_event(simulation, s), s)

    @classmethod
    def copy_look(cls, settings: dict[str, Any], ref: str) -> dict[str, Any]:
        """Every other alert's fonts and colours as the one named ("twitch:follow") has them: what's on its Big
        Message, Shadow, Sub Message and Style cards."""
        place, kind = ref.split(":")[:2]
        mine = _card(place, kind)
        s = {**cls.defaults, **settings}
        keys = {title: keys for title, keys in CARDS}
        own = place_key(place, kind, "")
        parts = [k[len(own):] for part in LOOK_CARDS for k in keys.get(mine + part, ()) if k.startswith(own)]
        parts.append("own_look")
        return {place_key(p, k, part): s[place_key(place, kind, part)] for p, k in _ALL if (p, k) != (place, kind)
                for part in parts if place_key(p, k, part) in cls.defaults}

    @classmethod
    def simulations(cls, settings: dict[str, Any]) -> list[tuple[str, str, str]]:
        """Every kind it shows (those switched on), as each platform has it."""
        from sprigcast.events import simulations_for

        s = {**cls.defaults, **settings}
        out = []
        for sim in simulations_for((*KINDS, "share", "likes", HELLO, HYPE), tuple(PLACE_KINDS)):
            kind = sim[0].split(":")[1]
            if kind not in PLACE_KINDS.get(sim[2], ()) or not s.get(place_key(sim[2], kind, "on"), True):
                continue
            out.append(sim)
            rows = alert_versions.versions(s, sim[2], kind)
            out += [(f"{sim[0]}:#{row['id']}", f"{sim[1]}: {name}", sim[2])
                    for row, name in zip(rows, alert_versions.names(rows))]
        out += [(f"{MINE}:{row['id']}", str(row.get("name") or "My Alert"), "") for row in alert_versions.mine(s)
                if row.get("on", True)]
        return out

    def simulate(self, simulation: str) -> bool:
        """The made-up event waits its turn like a real one, with its card and sound; nothing reaches a platform."""
        try:
            event = made_event(simulation, self.settings)
        except ValueError:
            return False
        return self.offer(event, test=True, preview=True)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._lock = threading.Lock()
        self._waiting: deque[Showing] = deque()
        self._now: Showing | None = None
        self._readying: Showing | None = None  # the next alert, its box said before it shows (_ready_place)
        self._ready_since = 0.0
        self._box_said = False
        self._ended_at = 0.0
        self._skip = False
        self._chat_version, self._chat_at = -1, None  # how far chat was read for My Alerts' commands
        self._used: dict[str, float] = {}  # one of My Alerts -> when its command last played it
        self._hidden_key: tuple | None = None
        self._w = W
        self._h = H
        self._card_px: np.ndarray | None = None  # the words' card, kept while a picture moves under it
        self._stage_frame_maker = painted.Frame()
        self._stage = painted.Aside(self._stage_frame_maker)
        self._stage_plan: tuple | None = None  # (the Showing, Setup, its plan) of the stage showing
        self._shown_media: tuple | None = None  # what the last frame with a picture showed
        self._sound: np.ndarray | None = None  # what's playing, read by the mixer thread
        self._sound_at = 0
        self._sound_heard = True  # (log once per sound: _start_sound sets it False)
        self._sound_volume = 1.0  # the playing alert's own Volume
        self._quiet: np.ndarray | None = None
        self._fx: tuple | None = None  # the effect playing (effect_now)
        self._fx_sound: np.ndarray | None = None  # its sound, read by the mixer thread
        self._fx_at = 0
        self.status = "waiting for an alert"
        _WALLS.add(self)  # until the engine puts it to sleep (not on air)

    @property
    def size(self) -> tuple[int, int]:
        return self._w, self._h

    def _media_tall(self, event: StreamEvent) -> int:
        return _tall(event_settings(self.settings, event))

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()
        self._stage.forget()
        self._stage_plan = None  # an alert on screen takes the new layout, words and sizes at once
        self._shown_media = None
        with self._lock:
            for showing in (*self._waiting, *((self._now,) if self._now is not None else ())):
                self._take_media(showing)
        # read the sounds now, so the first alert of each isn't silent
        SOUNDS.preload(str(settings.get(place_key(place, kind, "sound")) or "") for place, kind in _ALL)

    def _take_media(self, showing: Showing) -> None:
        """The picture and sound the settings give this alert now (picked as it came in, or changed since)."""
        settings, event = with_version(self.settings, showing.event), showing.event
        showing.sound = str(settings.get(place_key(event.platform, event.kind, "sound")) or "")
        media = media_of(settings, event)
        if media and not showing.sound and is_video(media):
            showing.sound = media  # a video with no sound file of its own plays its own sound
        tall = self._media_tall(event)
        if showing.player is not None:
            if media != showing.media:
                showing.player.stop()
                showing.player = VideoPlayer(media, tall) if is_video(media) else None
            else:
                showing.player.tall = tall  # its next pictures come at the new size
        elif showing is self._now and media != showing.media and is_video(media):
            showing.player = VideoPlayer(media, tall)
        showing.media = media
        if media and not is_video(media):
            PICTURES.get(media, tall)
        self._want_box(showing)

    # On air and off -----------------------------------------------------------------------------------------

    def wake(self) -> None:
        _WALLS.add(self)
        self.update(self.settings)

    def _want_box(self, showing: Showing) -> None:
        from sprigcast.core import workers

        if not showing.partnered:  # (plan part 5) their partner's cheer is painted ahead, on a helper (~0.3 s)
            showing.partnered, showing.partner = True, partner_of(showing.event)
            if showing.partner:
                workers.run(cheer_picture, showing.partner["critter"], 0, round(CHEER_SIDE * self.detail),
                            name="alert-partner")
        settings = event_settings(self.settings, showing.event)
        asked = (showing.media, _tall(settings), repr(stage_setup(settings)), words(showing.event, settings))
        if asked == showing.asked:
            return
        showing.asked, showing.box = asked, None

        def work() -> None:
            try:
                box = alert_box(showing.event, settings, showing.media)
            except Exception as exc:  # noqa: BLE001 (gone, not a picture...): the card's
                log.info("alert box not known (%s)", type(exc).__name__)
                box = (W, H)
            if showing.asked == asked:
                showing.box = box

        if showing.media:
            workers.run(work, name="alert-box")
        else:
            work()

    def _ready_place(self, showing: Showing, now: float) -> bool:
        """(user 2026-12-22) an alert of another size than the last one: its box is said first, with nothing on screen,
        so its places have moved (its edge or middle kept) before it shows. Else it showed off its spot and jumped."""
        if self._readying is not showing:
            self._readying, self._ready_since, self._box_said = showing, now, False
            self._want_box(showing)  # (asked as it came in: only when its words or settings changed since)
        if self._box_said:
            return now - self._ready_since >= PLACE_S
        if showing.box is None:
            return now - self._ready_since >= BOX_LATE_S  # a big video read slowly: shown anyway
        if showing.box == (self._w, self._h) and getattr(self, "measured", False):
            return True
        self._w, self._h = showing.box
        self.measured = True  # a real alert's box, not the start size
        self._box_said, self._ready_since = True, now
        return False

    def sleep(self) -> None:
        _WALLS.discard(self)
        with self._lock:
            self._waiting.clear()
            if self._now is not None and self._now.player is not None:
                self._now.player.stop()
            self._now = None
        self._sound = None
        self._card_px = None
        self._stage_plan = None
        self._frame.release()
        self._stage_frame_maker.release()

    def stop(self) -> None:
        self.sleep()

    # Events in (UI thread) ------------------------------------------------------------------------------------

    def offer(self, event: StreamEvent, test: bool = False, preview: bool = False) -> bool:
        settings = self.settings
        if not test and not wanted(event, settings):
            return False
        if not event.id and not event.at:  # (told apart from the last one, for the versions picked at random)
            event = replace(event, at=time.monotonic())
        coming = Showing(event, heard=time.monotonic())
        coming.made_up = preview
        self._take_media(coming)
        SOUNDS.get(coming.sound)  # start reading it while it waits
        avatars.want(event)  # and the viewer's profile picture (user 2026-12-08, as Streamer.bot does)
        with self._lock:
            if preview:  # another preview takes the last one's place at once; real alerts are never cut short
                self._waiting = deque(w for w in self._waiting if not w.made_up)
                self._skip = self._skip or (self._now is not None and self._now.made_up)
                self._waiting.append(coming)
                return True
            if event.kind == "gift" and event.user:  # more gifts from one viewer while they wait: one card
                for waiting in self._waiting:
                    if waiting.event.kind == "gift" and _giver(waiting.event) == _giver(event):
                        waiting.event = replace(waiting.event, amount=waiting.event.amount + event.amount)
                        self._take_media(waiting)  # (the total may reach a version of its own)
                        return True
            self._waiting.append(coming)
            while len(self._waiting) > MOST_WAITING:
                self._waiting.popleft()
        return True

    def skip(self) -> None:
        self._skip = True

    def _asked(self) -> list[StreamEvent]:
        """The chat commands of My Alerts typed since the last look (render thread; nothing while chat is quiet)."""
        from sprigcast import chat_bot
        from sprigcast.chat.feed import FEED

        if FEED.version == self._chat_version:
            return []
        self._chat_version, lines = FEED.snapshot()
        before = self._chat_at
        self._chat_at = max((line.at for line in lines), default=before or 0.0)
        commands = alert_versions.chat_words(self.settings)
        if before is None or not commands:  # what was said before Alerts came on air plays nothing
            return []
        out = []
        for line in lines:
            m = line.message
            if line.at <= before or m.notice or not m.text.startswith("!") or getattr(m, "ignored", "") not in ("", "own"):
                continue
            word, _, rest = m.text[1:].strip().partition(" ")
            row = commands.get(word.lower())
            if row is None or not chat_bot._rank_ok(str(row.get("who") or "everyone"), m.badges):
                continue
            if line.at - self._used.get(row["id"], -1e9) < _n(row, "wait", 30, 0, 86_400):
                continue
            self._used[row["id"]] = line.at
            out.append(mine_event(row, m.user, m.platform, m.user_id, rest.strip(), getattr(m, "picture", "") or ""))
        return out

    # The picture (render thread) ------------------------------------------------------------------------------

    def _next(self, now: float) -> Showing | None:
        with self._lock:
            current = self._now
            if current is not None and (self._skip or now - current.since >= self._lasts(current)):
                if current.player is not None:
                    current.player.stop()
                    current.player = None
                self._now, current, self._ended_at = None, None, now
                self._sound = None
            self._skip = False
            # (user 2026-12-31: "it said i already redeemed it the overlay still showed on screen that it was done")
            while current is None and self._waiting and community.given_back(self._waiting[0].event):
                self._waiting.popleft()
            if current is None and self._waiting and (not _PAUSED[0] or self._waiting[0].made_up) and now - self._ended_at >= GAP_S:
                redeem = self._waiting[0].event.kind == "redeem"
                if redeem and now - self._waiting[0].heard < ANSWER_S and community.of_a_plugin(self._waiting[0].event):
                    return None  # its plugin may still turn it down
                if redeem and community.stage_busy(KIND, self.settings, now):
                    return None  # a redemption waits its turn in its queue (user 2026-12-08)
                if not self._ready_place(self._waiting[0], now):
                    return None
                self._readying = None
                current = self._now = self._waiting.popleft()
                current.since = now
                self._start_sound(current, now)
                self._start_effect(current, now)
                if redeem:  # its turn in the queue is as long as it stays up
                    community.stage_hold(KIND, self._lasts(current), now, self.settings)
                if current.media and is_video(current.media):
                    current.player = VideoPlayer(current.media, self._media_tall(current.event))
            if current is not None and not current.sounded:
                self._start_sound(current, now)
            return current

    def _start_effect(self, current: Showing, now: float) -> None:
        """(user 2026-12-31) its Effect, over the whole canvas while it shows (an Alert Effects sprig draws it), with
        its sound under the alert's own unless Effect Sound is off. The sound is made on a helper (a few ms)."""
        event = current.event
        own = with_version(self.settings, event)
        effect = str(own.get(place_key(event.platform, event.kind, "effect")) or "")
        if effect not in alert_effects.KNOWN:
            return
        current.effect = effect
        lasts = self._lasts(current)
        seed = (zlib.crc32(f"{event.id}{event.user}{now}".encode()) & 0xFFFF) or 1
        self._fx = (effect, now, lasts, seed, int(event.amount or 0))
        sounded = bool(own.get(place_key(event.platform, event.kind, "effect_sound"), True))
        log.info("alerts: %s %s plays its %s effect (%.1f s, sound %s)", event.platform, event.kind, effect, lasts,
                 "on" if sounded else "off")
        if not sounded:
            self._fx_sound = None
            return
        mine = self._fx

        def make() -> None:
            try:
                made = alert_effects.track(effect, lasts, SOUND_RATE, seed)
            except Exception as exc:  # noqa: BLE001 (the effect still shows; it's only quiet)
                log.info("alerts: the %s effect's sound wasn't made (%s)", effect, type(exc).__name__)
                return
            if self._fx is mine and made is not None:  # (no newer alert took its place meanwhile)
                self._fx_at = max(0, int((time.monotonic() - now) * SOUND_RATE))
                self._fx_sound = made

        threading.Thread(target=make, name="alert effect sound", daemon=True).start()

    def effect_now(self) -> tuple | None:
        """(effect, came on at, the alert's length, seed, amount) while an effect still has something on screen."""
        fx = self._fx
        if fx is None or not alert_effects.busy(fx[0], time.monotonic() - fx[1], fx[2]):
            return None
        return fx

    def _lasts(self, showing: Showing) -> float:
        """How long it stays up: Show For, or until its sound has played all the way through (user 2026-12-29)."""
        return max(stays_up(self.settings, showing.event), showing.sound_ends)

    def _start_sound(self, current: Showing, now: float) -> None:
        """Its sound, as it comes on. A file read for the first time (a video's own sound most of all) lands a moment
        after the picture: it starts then, rather than the first alert of each being silent."""
        samples = SOUNDS.get(current.sound)
        if samples is not None and now - current.since <= SOUND_LATE_S:
            event = current.event
            own = with_version(self.settings, event)
            self._sound_volume = _n(own, place_key(event.platform, event.kind, "volume"), 100, 0, 200) / 100
            self._sound_at, self._sound = 0, samples
            self._sound_heard = False
            current.sound_ends = now - current.since + len(samples) / SOUND_RATE
            # (Dew, PC 0.7-3: a previewed Follow sound left no trace) say what plays, and how loud
            log.info("alerts: %s %s sound (%s) plays, %.1f s at volume %d%% (sound level %d%%)", event.platform,
                     event.kind, _kind_of(current.sound), len(samples) / SOUND_RATE, round(self._sound_volume * 100),
                     _n(self.settings, "sound_level", 100, 0, 200))  # the file's type only: no file names in the log
        elif current.sound and samples is None and now - current.since > SOUND_LATE_S and not current.sounded:
            log.info("alerts: a %s sound wasn't ready to play in time (missing, or not a sound SprigCast reads): "
                     "silent", _kind_of(current.sound))
        current.sounded = samples is not None or not current.sound or now - current.since > SOUND_LATE_S

    def video_frame(self) -> np.ndarray | None:
        settings = self.settings
        for event in hellos(live_for_viewers() is not None):  # (each Alerts leaf on air gets them)
            log.info(f"alerts: partner hello for a {event.platform} viewer")
            for wall in list(_WALLS):
                wall.offer(event)
        for event in self._asked():
            self.offer(event)
        showing = self._next(time.monotonic())
        if showing is None and on_screen.editing(self.id) and not (self._readying is not None and self._box_said):  # Build, nothing going out: the sample shows where it sits
            self._hidden_key = None
            frame = self._card.picture(("editing", self.detail), _editing_picture,
                                       type(self), dict(settings), self.detail)
            if frame is not None:  # (user 2026-12-21) a stage keeps its own height: never squashed into a card's
                self._w, self._h = self._card.box or (self._card.width(frame), H)
            return frame
        if showing is None:
            missing = TWITCH_MISSING[0]
            self.status = f"{len(self._waiting)} waiting" if self._waiting else (
                f"Connect Twitch again once so {missing} show (Settings › Going Live › Destinations)" if missing
                else "waiting for an alert")
            key = ("hidden", self._w, self._h)
            if key == self._hidden_key:
                return None
            self._hidden_key = key
            self._card.drop()
            self._stage.drop()
            self._stage_plan = None
            self._card_px = None
            self._shown_media = None
            self._frame.release()
            self._stage_frame_maker.release()
            return painted.clear_frame(self._w, self._h)
        self._hidden_key = None
        self.status = "showing an alert"
        lasts = self._lasts(showing)
        settings = event_settings(settings, showing.event)
        if staged(settings, showing.media):
            return self._stage_frame(showing, settings, lasts)
        big, small = words(showing.event, settings, mark=True)
        tag = tag_of(showing.event)
        gone = max(0.0, time.monotonic() - showing.since)
        # (a few steps, not every frame; the first is already a step in: an alert's first picture is never empty)
        enter = min(ENTER_STEPS, int(gone / ENTER_S * ENTER_STEPS) + 1) / ENTER_STEPS
        left = 1 - min(LINE_STEPS, int(gone / lasts * LINE_STEPS)) / LINE_STEPS
        photo = avatars.ready(showing.event)  # (arrives a moment after the alert at the latest: drawn again then)
        if not showing.partnered:
            showing.partnered, showing.partner = True, partner_of(showing.event)
        cheer = int(gone * CHEER_FPS) if showing.partner and gone < CHEER_S else -1
        key = (big, small, cards.look_of(settings).key, self.detail, tag, enter, left, photo is not None, cheer)
        frame = self._card.picture(key, paint_alert, showing.event, dict(settings), self.detail, left, enter, cheer,
                                   showing.partner)
        if not showing.media:
            if frame is not None:
                self._w, self._h = self._card.width(frame), H
            return frame
        if frame is not None:
            self._card_px = np.array(frame)  # kept: the picture under it changes on its own
            self._card_k = self._card.detail(frame)  # its pixels per unit: the box is in units
        if self._card_px is None:
            return None
        picture, which = self._picture_now(showing)
        shown = (id(self._card_px), which)
        if shown == self._shown_media:
            return None  # nothing new: GIF frame, video picture and words as last time
        self._shown_media = shown
        k = getattr(self, "_card_k", 1.0) or 1.0
        out = with_picture(self._card_px, at_detail(picture, k), str(settings.get("text_at") or "bottom"))
        self._w, self._h = max(1, round(out.shape[1] / k)), max(1, round(out.shape[0] / k))
        return out

    def _stage_frame(self, showing: Showing, settings: dict[str, Any], lasts: float) -> np.ndarray | None:
        """(user 2026-12-20) the alert as a stage: its picture, big words and moving scene, drawn on the pictures
        lane at most STAGE_FPS times a second, and not at all while nothing on it moves."""
        picture, which = self._picture_now(showing) if showing.media else (None, None)
        gone = max(0.0, time.monotonic() - showing.since)
        if showing.media and picture is None and gone < 1.5:
            return None  # the GIF or video's first picture is a moment away: it comes in with it
        made = self._stage_plan
        size = (picture.shape[1], picture.shape[0]) if picture is not None else None
        if made is None or made[0] is not showing or (size is not None and size != made[3]):
            big, small = words(showing.event, settings)
            setup = stage_setup(settings)
            title = stage_title(showing.event)
            made = self._stage_plan = (showing, setup, alert_stage.plan(setup, size, big, small, title), size,
                                       big, small, title)
        _showing, setup, the_plan, _size, big, small, title = made
        moves = alert_stage.moving(setup, False, gone, lasts)  # (a GIF or video's own pictures change `which`)
        step = int(gone * alert_stage.STAGE_FPS) if moves else "still"
        key = ("stage", id(showing), step, which, self.detail)
        frame = self._stage.picture(key, alert_stage.paint, setup, the_plan, picture, big, small, title, gone, lasts,
                                    self.detail)
        if frame is not None and self._stage.box:
            self._w, self._h = self._stage.box
        return frame

    def _picture_now(self, showing: Showing) -> tuple[np.ndarray | None, Any]:
        """The picture under the words right now, and something that changes when it does."""
        if showing.player is not None:
            return showing.player.latest, showing.player.count
        made = PICTURES.get(showing.media, self._media_tall(showing.event))
        if not made:
            return None, None
        frames, seconds = made
        if len(frames) == 1:
            return frames[0], (showing.media, 0)
        at = (time.monotonic() - showing.since) % sum(seconds)
        for i, s in enumerate(seconds):
            if at < s:
                return frames[i], (showing.media, i)
            at -= s
        return frames[-1], (showing.media, len(frames) - 1)

    # Sound (mixer thread) -------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        block = self._alert_block(count)
        fx = self._fx_sound
        if fx is None:
            return block
        at = self._fx_at
        part = fx[at:at + count]
        self._fx_at = at + count
        if len(part) < count:
            self._fx_sound = None
        if not len(part):
            return block
        out = block.copy() if block is self._quiet else block
        out[:len(part)] += part * (_n(self.settings, "sound_level", 100, 0, 200) / 100)
        return out

    def _alert_block(self, count: int) -> np.ndarray:
        sound = self._sound
        if sound is None:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        at = self._sound_at
        if not self._sound_heard:  # once a sound: it reached the mixer (else nothing pulls Alerts' sound)
            self._sound_heard = True
            log.info("alerts: the sound reached the mixer")
        block = sound[at:at + count]
        self._sound_at = at + count
        if len(block) < count:
            self._sound = None
            block = np.concatenate([block, np.zeros((count - len(block), 2), dtype=np.float32)])
        level = _n(self.settings, "sound_level", 100, 0, 200) / 100 * self._sound_volume
        return block * level if level != 1 else block.copy()


# Alert Effects (user 2026-12-31 "turn that fireworks effect into an alert effect ... triggered with special alerts like
# a specific bit amount"): a sprig of its own over the whole canvas, where the Effect an alert (or one of its versions)
# picked is drawn while it shows. Its sound comes with the alert's (Alerts' read_block), so a tall twin is silent.

EFFECTS_KIND = "alert_effects"
FX_W, FX_H = 1920, 1080
FX_FPS = 30  # (the list costs about a millisecond to make; nothing at all while no effect plays)


def playing_effect() -> tuple | None:
    """The newest effect still on screen, of every Alerts leaf on air: (effect, since, lasts, seed, amount)."""
    found = [fx for wall in list(_WALLS) if (fx := wall.effect_now()) is not None]
    return max(found, key=lambda fx: fx[1]) if found else None


@register(EFFECTS_KIND)
class AlertEffectsSource(Source):
    label = "Alert Effects"
    defaults: dict[str, Any] = {}
    settings_in = KIND  # its Settings opens Alerts', where each alert picks its Effect
    sleeps = True
    keeps_picture = True
    in_screenshots = True
    own_sprig = (FX_W, FX_H)  # over the whole canvas, on top
    tall_twin = (FX_H, FX_W)  # a vertical canvas gets its own, shaped for it: never squeezed into the middle
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0, simulation: str | None = None):
        """Fireworks a second and a half in (the pop-up's Preview)."""
        d = drawn.Drawn(FX_W // 2, FX_H // 2)
        alert_effects.draw(d, "fireworks", 1.6, FX_W // 2, FX_H // 2, 6.0, seed=3)
        return d.paint()

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._shown: tuple | None = None  # (effect's start, its step) last drawn
        self._clear = True
        self.status = "waiting for an alert with an effect"

    @property
    def size(self) -> tuple[int, int]:
        return (FX_H, FX_W) if self.settings.get("follows") else (FX_W, FX_H)

    def sleep(self) -> None:
        self._frame.release()
        self._shown = None
        alert_effects.rest()

    def video_frame(self):
        fx = playing_effect()
        w, h = self.size
        if fx is None:
            self._shown = None
            if self._clear:
                return None
            self._clear = True
            self._frame.release()
            self.status = "waiting for an alert with an effect"
            return painted.clear_frame(w, h)
        effect, since, lasts, seed, amount = fx
        t = time.monotonic() - since
        step = (since, int(t * FX_FPS))
        if step == self._shown:
            return None
        self._shown, self._clear = step, False
        self.status = f"playing {effect}"
        d = drawn.Drawn(w, h)
        alert_effects.draw(d, effect, t, w, h, lasts, seed, amount=amount)
        return d if drawn.wanted() else self._frame(d.paint())


# Apps ----------------------------------------------------------------------------------------------------------


def _walls(api) -> list:
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Alerts first (+ → Plugins → Alerts).")
    return list(_WALLS)


def _test(api, data):
    kind = str(data.get("kind") or "follow")
    if kind not in (*KINDS, HYPE):
        raise ApiError("bad_request", f"kind: one of {', '.join((*KINDS, HYPE))}")
    walls = _walls(api)
    if not walls:
        raise ApiError("not_allowed", "Alerts isn't on air.")
    for wall in walls:
        wall.offer(sample(kind), test=True)
    return {"sent": kind}


def _settings(api) -> dict[str, Any]:
    source = next((s for s in api.col.sources if s.kind == KIND), None)
    if source is None:
        raise ApiError("not_found", "Add Alerts first (+ → Plugins → Alerts).")
    return source.settings or {}


def _play(api, data):
    row = alert_versions.find(_settings(api), str(data.get("name") or ""))
    if row is None:
        raise ApiError("not_found", "None of My Alerts has that name.")
    walls = _walls(api)
    if not walls:
        raise ApiError("not_allowed", "Alerts isn't on air.")
    if not row.get("on", True):
        raise ApiError("not_allowed", f"{row.get('name') or 'That alert'} is switched off.")
    event = mine_event(row, str(data.get("viewer") or "")[:60], text=str(data.get("text") or ""))
    for wall in walls:
        wall.offer(event)
    return {"played": row.get("name") or ""}


def _get(api, data):
    return {"alerts": [{"name": row.get("name") or "", "on": bool(row.get("on", True))}
                       for row in alert_versions.mine(_settings(api))], "paused": bool(_PAUSED[0])}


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


register_action("alerts.test", "Show a made-up alert (follow, sub, resub, gift, cheer, raid, redeem, hype).",
                {"kind": "string"}, _test)
register_action("alerts.skip", "End the alert showing now.", {}, _skip)
register_action("alerts.pause", "Hold the alerts waiting (the one showing finishes).", {}, _pause)
register_action("alerts.resume", "Let the waiting alerts show again.", {}, _resume)


register_action("alerts.play", "Play one of My Alerts, by its name.",
                {"name": "the alert's name", "viewer": "?who started it, shown on the alert", "text": "?their message"}, _play)
register_action("alerts.get", "My Alerts: each one's name and whether it's on, and whether the queue is paused.", {},
                _get)


def _hotkeys(collection):
    return [(f"alerts:play:{row['id']}", f"Alerts: {row.get('name') or 'My Alert'}")
            for source in collection.sources if source.kind == KIND
            for row in alert_versions.mine(source.settings or {}) if row.get("on", True)]


def _run_hotkey(api, hid):
    if not hid.startswith("alerts:play:"):
        return None
    try:
        return f"Alerts: played {_play(api, {'name': hid[len('alerts:play:'):]})['played']}."
    except ApiError as exc:
        return str(exc)


def _hear_kick(api) -> None:
    """With Kick's Points alert on, every Kick redemption is looked for, not only those of rewards a plugin runs."""
    settings = community.settings_of(api, KIND, {})
    community.hear_kick_redeems(KIND, bool(settings) and bool(settings.get(place_key("kick", "redeem", "on"))))


_KICK_TIMER = community.every(5000, _hear_kick)


def _chat_wanted(collection) -> bool:
    """One of My Alerts has a chat command: your chats are read for it, with the Chat panel closed too."""
    return any(source.kind == KIND and alert_versions.chat_words(source.settings or {}) for source in collection.sources)


register_hotkeys(_hotkeys, _run_hotkey)
register_event_watcher(lambda _api, _message: None, _chat_wanted)


# (Petal pc-08 ALERTS-SPEC, user OK 2026-12-29 "Looks good") the pop-up: Quick Start, then a step per place and My
# Alerts, drawn by the app's alerts_page: cards, each alert's versions, four tabs. Pick a Look comes last by itself.
AlertsSource.alerts_page = True
AlertsSource.own_pages = (*(PLACE_NAMES[p] for p in PLACE_KINDS), "My Alerts")
AlertsSource.steps = (("Quick Start", ("sound_level", *community.WAIT_KEYS)), *((t, ()) for t in AlertsSource.own_pages))
AlertsSource.unshown = ("show_for",)  # an alert with no Stays Up of its own still goes by it
