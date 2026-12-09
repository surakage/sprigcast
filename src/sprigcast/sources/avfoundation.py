"""Cameras and microphones on a Mac, through FFmpeg's AVFoundation input (in the PyAV SprigCast already ships).

Windows reads cameras through DirectShow and sound through WASAPI; a Mac has neither, and until now listed no
camera or mic at all (the user's MacBook Pro on test build 25, 2026-11-29: "can't find the built in camera").

FFmpeg lists AVFoundation's devices as log lines when asked to open nothing with list_devices, like DirectShow's
list (sources/camera.dshow_modes):

    AVFoundation video devices:
    [0] FaceTime HD Camera
    [1] Capture screen 0
    AVFoundation audio devices:
    [0] MacBook Pro Microphone

Screens are left out of the camera list (screen capture comes later).

iPhone Screen (user 2026-11-29): a Mac shows a plugged-in iPhone's or iPad's screen to apps as one more video
device, as QuickTime's movie recording does, once the app asks Core Media IO for "screen capture devices"
(allow_phone_screens, at the first listing). The phone must be unlocked and have trusted this Mac once. Its name is
the phone's own ("Sam's iPhone"); Continuity Camera's is "... iPhone Camera", a camera like any other. macOS asks the person once before SprigCast
may use the camera or the microphone (NSCameraUsageDescription and NSMicrophoneUsageDescription in Info.plist);
until they say yes, a device opens with nothing, and the source says so.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
import time

log = logging.getLogger(__name__)

FORMAT = "avfoundation"
_ENTRY = re.compile(r"\[(\d+)\]\s+(.+?)\s*$")
_SCREEN = re.compile(r"^Capture screen \d+$")
LIST_TTL_S = 2.0  # a picker opening and the source starting share one listing

_lock = threading.Lock()
_cached: tuple[float, tuple[list[tuple[int, str]], list[tuple[int, str]]]] | None = None


_PHONE = re.compile(r"\b(iphone|ipad)\b", re.IGNORECASE)
_allowed = False
_allow_tried = float("-inf")  # when asking failed: asked again after ALLOW_RETRY_S
ALLOW_RETRY_S = 30.0


def is_phone_screen(name: str) -> bool:
    """An iPhone's or iPad's screen over USB, not its camera (Continuity Camera ends in "Camera")."""
    return bool(_PHONE.search(name)) and not name.rstrip().lower().endswith("camera")


def allow_phone_screens() -> bool:
    """Ask Core Media IO to list plugged-in iPhones and iPads as video devices (off by default for every app).
    Once per run; True when macOS took it."""
    global _allowed, _allow_tried
    if _allowed or sys.platform != "darwin" or time.monotonic() - _allow_tried < ALLOW_RETRY_S:
        return _allowed
    import ctypes

    class Address(ctypes.Structure):
        _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]

    def code(text: str) -> int:
        return int.from_bytes(text.encode("ascii"), "big")

    try:
        cmio = ctypes.CDLL("/System/Library/Frameworks/CoreMediaIO.framework/CoreMediaIO")
        # kCMIOHardwarePropertyAllowScreenCaptureDevices on kCMIOObjectSystemObject (1), global scope, main element
        where = Address(code("yes "), code("glob"), 0)
        yes = ctypes.c_uint32(1)
        status = cmio.CMIOObjectSetPropertyData(ctypes.c_uint32(1), ctypes.byref(where), ctypes.c_uint32(0), None,
                                                ctypes.c_uint32(4), ctypes.byref(yes))
    except Exception as exc:  # noqa: BLE001
        log.info("Mac devices: iPhone screens can't be listed (%s); asked again in %.0f s", exc, ALLOW_RETRY_S)
        _allow_tried = time.monotonic()  # tried again later this run, not never (Maple, 0.6 build 3)
        return False
    _allowed = status == 0
    if not _allowed:
        _allow_tried = time.monotonic()
    log.info("Mac devices: iPhone and iPad screens over USB %s", "listed" if status == 0 else f"refused ({status})")
    return status == 0


def available() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        import av

        return FORMAT in av.formats_available
    except Exception:  # noqa: BLE001
        return False


def parse_listing(lines: list[str]) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """(cameras, microphones) as (index, name), from FFmpeg's AVFoundation listing. Screens are left out."""
    video: list[tuple[int, str]] = []
    audio: list[tuple[int, str]] = []
    into = None
    for line in lines:
        text = str(line)
        if "video devices" in text:
            into = video
            continue
        if "audio devices" in text:
            into = audio
            continue
        match = _ENTRY.search(text)
        if match and into is not None:
            index, name = int(match.group(1)), match.group(2)
            if into is video and _SCREEN.match(name):
                continue
            into.append((index, name))
    return video, audio


def last_listing() -> tuple[float, tuple[list[tuple[int, str]], list[tuple[int, str]]]] | None:
    """The last listing made, (its monotonic time, (cameras, microphones)), or None: never waits, never lists
    (a drop-down filling itself on the window's thread; a listing on a worker held the lock 632 ms, Mac
    V1 build 7, 2026-12-05)."""
    return _cached


def list_devices(fresh: bool = False, max_age: float = LIST_TTL_S) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """(cameras, microphones) on this Mac; empty lists anywhere else or when FFmpeg can't say. A listing up to
    max_age seconds old is reused (a fresh one takes most of a second)."""
    global _cached
    if not available():
        return [], []
    with _lock:
        now = time.monotonic()
        if not fresh and _cached is not None and now - _cached[0] < max_age:
            return _cached[1]
        import av
        import av.logging as avlog

        if not _allowed:
            allow_phone_screens()
            time.sleep(0.5)  # macOS adds a plugged-in phone a moment after it's allowed
        old = avlog.get_level()
        avlog.set_level(avlog.INFO)  # the list comes as log lines, which PyAV drops by default
        try:
            with avlog.Capture(False) as logs:
                try:
                    av.open("", format=FORMAT, options={"list_devices": "true"}).close()
                except Exception:  # noqa: BLE001 (listing always "fails": there is nothing to open)
                    pass
        finally:
            avlog.set_level(old)
        lines = [str(entry[-1]) if isinstance(entry, tuple) else str(entry) for entry in logs]
        found = parse_listing(lines)
        if not any(found):
            log.info("Mac devices: AVFoundation listed none (%d lines)", len(lines))
        phones = sum(is_phone_screen(name) for _i, name in found[0])
        if phones != getattr(list_devices, "phones", None):
            list_devices.phones = phones
            log.info("Mac devices: %d camera(s), %d iPhone/iPad screen(s), %d microphone(s)",
                     len(found[0]) - phones, phones, len(found[1]))
        _cached = (now, found)
        return found


NOTHING_YET_GIVE_UP_S = 5.0  # a device that has had nothing for this long is taken as gone
NOTHING_YET_NAP_S = 0.004


def _nothing_yet(exc: BaseException) -> bool:
    import errno

    return isinstance(exc, BlockingIOError) or getattr(exc, "errno", None) in (errno.EAGAIN, errno.EWOULDBLOCK)


def packets(container, stream, stopped, give_up_s: float = NOTHING_YET_GIVE_UP_S):
    """container.demux(stream), going on through "nothing yet". FFmpeg's AVFoundation input answers a read before
    the camera's or mic's next frame has come with EAGAIN ("Resource temporarily unavailable"); taken as fatal,
    the built-in camera said unplugged and the mic restarted every 2 s (user's MacBook Pro, build 26, row 121).
    It only gives up after give_up_s with nothing at all. stopped(): True ends it."""
    waiting_since = None
    while not stopped():
        try:
            for packet in container.demux(stream):
                waiting_since = None
                yield packet
                if stopped():
                    return
            return  # the input ended
        except Exception as exc:
            if not _nothing_yet(exc):
                raise
            now = time.monotonic()
            if waiting_since is None:
                waiting_since = now
            elif now - waiting_since > give_up_s:
                raise
            time.sleep(NOTHING_YET_NAP_S)


def phone_screens(quiet: bool = False) -> list[str]:
    """Plugged-in iPhones and iPads whose screens can be shown, by name. quiet: a leaf's own look, not logged (the
    count is logged when it changes, list_devices)."""
    cameras = list_devices(fresh=True)[0]
    phones = [name for _i, name in cameras if is_phone_screen(name)]
    if not quiet:  # each pop-up look said (Maple, 0.6 build 3: repeated "none" left no trace of what it saw)
        log.info("Mac devices: phone screen look: %s (of %d video devices)", ", ".join(phones) or "none",
                 len(cameras))
    return phones


def phone_modes(fps: int) -> list[dict[str, str]]:
    """A phone's screen comes at its own size: only a frame rate is asked for."""
    return [{"framerate": r} for r in dict.fromkeys([str(fps), "60", "30"])]


def camera_modes(width: int, height: int, fps: int) -> list[dict[str, str]]:
    """Options to open a camera with, best first. AVFoundation refuses a frame rate the camera doesn't have (and
    FFmpeg's default, 29.97, isn't one on Apple's FaceTime cameras), so whole rates are asked for, down to 30."""
    rates = list(dict.fromkeys([str(fps), "30", "25", "15"]))
    modes = [{"video_size": f"{width}x{height}", "framerate": r, "pixel_format": "nv12"} for r in rates]
    modes += [{"video_size": f"{width}x{height}", "framerate": r} for r in rates]
    modes += [{"video_size": "1280x720", "framerate": "30"}, {"framerate": "30"}]
    return modes


def open_camera(name: str, width: int, height: int, fps: int, errors: list[str] | None = None):
    """The camera opened (a PyAV container), or None. `name` is AVFoundation's name for it."""
    import av

    phone = is_phone_screen(name)
    for mode in phone_modes(fps) if phone else camera_modes(width, height, fps):
        try:
            container = av.open(f"{name}:none", format=FORMAT, options=mode)
        except Exception as exc:  # noqa: BLE001 (mode not offered, busy, not allowed yet)
            if errors is not None:
                errors.append(f"{mode}: {exc}")
            continue
        if phone:
            video = container.streams.video[0].codec_context if container.streams.video else None
            log.info("iPhone screen opened with %s: %s, %d sound stream(s)", mode,
                     f"{video.width}x{video.height}" if video else "no picture", len(container.streams.audio))
        else:
            # What was asked too: the stream report said "asked 1920x1080 at 60 fps" beside a camera opened at
            # 720p30 with nothing saying the bigger modes were refused (Mac build 36).
            log.info("Mac camera %r opened with %s (asked %dx%d at %d fps)", name, mode, width, height, fps)
        return container
    return None


def open_microphone(name: str):
    """The microphone opened (a PyAV container), or None. "default" is the one chosen in System Settings."""
    import av

    try:
        return av.open(f"none:{name}", format=FORMAT)
    except Exception as exc:  # noqa: BLE001
        log.info("Mac microphone %r didn't open: %s", name, exc)
        return None
