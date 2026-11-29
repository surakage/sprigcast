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

Screens are left out of the camera list (screen capture comes later). macOS asks the person once before SprigCast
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


def list_devices(fresh: bool = False) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """(cameras, microphones) on this Mac; empty lists anywhere else or when FFmpeg can't say."""
    global _cached
    if not available():
        return [], []
    with _lock:
        now = time.monotonic()
        if not fresh and _cached is not None and now - _cached[0] < LIST_TTL_S:
            return _cached[1]
        import av
        import av.logging as avlog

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
        _cached = (now, found)
        return found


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

    for mode in camera_modes(width, height, fps):
        try:
            container = av.open(f"{name}:none", format=FORMAT, options=mode)
        except Exception as exc:  # noqa: BLE001 (mode not offered, busy, not allowed yet)
            if errors is not None:
                errors.append(f"{mode}: {exc}")
            continue
        log.info("Mac camera %r opened with %s", name, mode)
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
