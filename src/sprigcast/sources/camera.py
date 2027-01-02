"""Webcam and capture-card source through DirectShow.

Frames are read with FFmpeg's DirectShow input (PyAV, already loaded for encoding). OpenCV is only
a fallback, imported if FFmpeg can't open the camera: on its own it adds about 90 MB of memory.

Devices are remembered by their system path and name rather than by index, because Windows
renumbers cameras when one is plugged in or out. A capture thread reads frames as they arrive;
if the camera is unplugged it keeps the last picture and tries to reopen it every two seconds.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

import numpy as np

from sprigcast import sprigcore
from sprigcast.core.frames import picture_array, reformat
from sprigcast.core.hdr_follow import hdr_of_trc
from sprigcast.core.mailbox import Mailbox
from sprigcast.core.picture_rate import CameraRate
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

RETRY_SECONDS = 2.0

# Sizes offered in the picker. The camera is asked for the smallest mode that covers the size picked.
SIZES = [(1920, 1080), (1280, 720), (640, 480)]


@dataclass(frozen=True)
class CameraDevice:
    index: int  # position in the backend's list right now; may change after replugging
    name: str
    path: str


def _cv2():
    log.info("loading OpenCV (camera fallback)")
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError("unavailable: opencv-python is not installed") from exc
    return cv2


_lister = None  # cv2_enumerate_cameras' native lister, once loaded (_dshow_backend)


def _dshow_backend():
    """cv2_enumerate_cameras' native DirectShow lister, loaded on its own straight from its file, or None.

    The package itself imports OpenCV just for a few constants. Loaded at start by the warm-up (core/warm.py):
    its first load, or OpenCV's when this one isn't there, held the window 318 ms when a camera's properties
    opened (PC, 2026-11-21).
    """
    if sys.platform != "win32":
        return None
    global _lister
    if _lister is not None:
        return _lister
    name = "cv2_enumerate_cameras._windows_backend"
    import glob
    import importlib.machinery
    import importlib.util
    import os

    try:
        spec = importlib.util.find_spec("cv2_enumerate_cameras")
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.submodule_search_locations:
        return None
    folder = list(spec.submodule_search_locations)[0]
    files = glob.glob(os.path.join(folder, "_windows_backend*.pyd"))
    if not files:
        return None
    libs = os.path.join(os.path.dirname(folder), "cv2_enumerate_cameras.libs")  # its bundled C++ runtime
    if os.path.isdir(libs):
        os.add_dll_directory(libs)
    loader = importlib.machinery.ExtensionFileLoader(name, files[0])
    module = importlib.util.module_from_spec(importlib.util.spec_from_file_location(name, files[0], loader=loader))
    loader.exec_module(module)
    # Kept here, never in sys.modules: PySide imports again every compiled module it finds there the first time
    # a new Qt class is used, and importing this one by name loads its package, which loads OpenCV: 83 MB and a
    # 318-407 ms stall on the window's thread when the first Control API app connected (PC, 2026-11-21).
    sys.modules.pop(name, None)
    _lister = module
    return module


def _dshow_list():
    """DirectShow's camera list as (name, device path) pairs, without importing OpenCV, or None."""
    module = _dshow_backend()
    return None if module is None else module.DSHOW_enumerate_cameras() or []


def warm_lister() -> str:
    """Load what lists cameras, off the window's thread (core/warm.py). Says which: "light", "opencv" or ""."""
    if sys.platform != "win32":
        return ""
    try:
        if _dshow_backend() is not None:
            return "light"
    except Exception as exc:  # noqa: BLE001
        log.info("camera list: the light lister didn't load (%s); OpenCV lists cameras", type(exc).__name__)
    try:
        _cv2()
        import cv2_enumerate_cameras  # noqa: F401
    except Exception:  # noqa: BLE001 (no cameras are listed then, as before)
        return ""
    return "opencv"


OWN_CAMERA = "SprigCast Camera"  # our own virtual camera: showing it in SprigCast would loop the picture


def list_cameras() -> list[CameraDevice]:
    """Cameras visible to DirectShow, in DirectShow's order, without SprigCast's own camera.

    Each keeps its DirectShow index, so leaving ours out doesn't shift the others.
    """
    return [c for c in _all_cameras() if c.name != OWN_CAMERA]


def v4l2_cameras(root: str = "/sys/class/video4linux") -> list[CameraDevice]:
    """Linux's cameras and capture cards (V4L2), by the name each gives: one per device. A webcam also lists a
    second node for its metadata; only the first of each device (its "index" 0) carries pictures."""
    from pathlib import Path

    found = []
    for node in sorted(Path(root).glob("video*"), key=lambda p: int(re.sub(r"\D", "", p.name) or 0)):
        try:
            if (node / "index").exists() and (node / "index").read_text().strip() != "0":
                continue
            name = (node / "name").read_text().strip()
            number = int(re.sub(r"\D", "", node.name))
        except (OSError, ValueError):
            continue
        found.append(CameraDevice(number, name or f"Camera {number}", f"/dev/{node.name}"))
    return found


def _all_cameras() -> list[CameraDevice]:
    if sys.platform.startswith("linux"):  # V4L2: every USB webcam and capture card, opened through OpenCV
        try:
            return v4l2_cameras()
        except Exception as exc:  # noqa: BLE001
            log.warning("could not list cameras: %s", exc)
            return []
    if sys.platform == "darwin":  # AVFoundation's list: the built-in camera, Continuity Camera, USB cameras
        from sprigcast.sources import avfoundation

        try:
            return [CameraDevice(i, name, "") for i, name in avfoundation.list_devices()[0]]
        except Exception as exc:  # noqa: BLE001
            log.warning("could not list cameras: %s", exc)
            return []
    try:
        found = _dshow_list()
    except Exception as exc:  # driver hiccup while listing
        log.warning("could not list cameras: %s", exc)
        return []
    if found is not None:
        return [CameraDevice(i, name, path or "") for i, (name, path) in enumerate(found)]
    try:
        cv2 = _cv2()
        from cv2_enumerate_cameras import enumerate_cameras
    except (ImportError, RuntimeError):
        return []
    try:
        return [CameraDevice(c.index, c.name, c.path or "") for c in enumerate_cameras(cv2.CAP_DSHOW)]
    except Exception as exc:  # driver hiccup while listing
        log.warning("could not list cameras: %s", exc)
        return []


_VIRTUAL = ("virtual", "vcam", "camera hub")
_NOT_A_CAMERA = ("capture", "hd60", "4k60", "4k x", "game", "screen")


def _plain(name: str) -> str:
    return name.replace("Ɩ", "l").replace("ı", "i").lower()  # Elgato spells its virtual camera "EƖgato"


def is_virtual(name: str) -> bool:
    """A camera another app makes (Camera Hub, OBS, Broadcast...): it costs that app's GPU work on top."""
    plain = _plain(name)
    return any(word in plain for word in _VIRTUAL) and name != OWN_CAMERA


_CAPTURE = ("capture", "hd60", "4k60", "4k x", "4k s", "live gamer", "avermedia", "magewell")


def card_cover_size(canvas_size: tuple[int, int] | None) -> tuple[int, int]:
    """The size a capture card is read at for a canvas: full HD, or the smallest size in SIZES that still covers the
    canvas when that is smaller (app/camera_dialog.py card_size)."""
    if canvas_size:
        covering = [s for s in SIZES if s[0] >= canvas_size[0] and s[1] >= canvas_size[1] and s <= (1920, 1080)]
        if covering:
            return min(covering, key=lambda s: s[0] * s[1])
    return (1920, 1080)


def small_cards(collection, canvas) -> list:
    """The capture cards on this canvas's blooms read at a size smaller than the canvas sends (not set to a device
    mode by hand): blown up, they look soft whatever the bitrate (Mikedog151, 12-16: a 640x480 card on a 1280x720
    canvas)."""
    on = {item.source for scene in collection.scenes if scene.canvas == canvas.id for item in scene.items}
    out_w, out_h = canvas.output_size()
    found = []
    for source in collection.sources:
        settings = source.settings or {}
        if source.kind != "camera" or source.id not in on or settings.get("capture_mode") == "custom":
            continue
        if not is_capture_card(str(settings.get("name") or source.name)):
            continue
        w, h = int(settings.get("width", 1280)), int(settings.get("height", 720))
        if w < out_w or h < out_h:
            found.append(source)
    return found


def keep_leaf_boxes(collection, source_id: str, old: tuple[int, int], new: tuple[int, int]) -> int:
    """A source now gives a picture of another size: every leaf showing it keeps its box on the canvas (scale and
    crop follow the new pixels). Mikedog151 (12-16) set his capture card from 640x480 to 1280x720 and the game,
    scaled 2x to fill at 640x480, came out twice the canvas. Returns the leaves changed."""
    if not (old and new and old[0] and old[1] and new[0] and new[1]) or tuple(old) == tuple(new):
        return 0
    kx, ky = new[0] / old[0], new[1] / old[1]
    changed = 0
    for scene in collection.scenes:
        for item in scene.items:
            if item.source != source_id:
                continue
            left, top, right, bottom = item.crop
            item.crop = (round(left * kx), round(top * ky), round(right * kx), round(bottom * ky))
            if not item.bounded:  # (a box with bounds keeps its size by itself)
                if item.scale_y is None:  # its own shape: the same width, as Swap With keeps it
                    item.scale = item.scale / kx
                else:  # stretched by hand: the same width and height
                    item.scale, item.scale_y = item.scale / kx, item.scale_y / ky
            changed += 1
    return changed


def grow_small_cards(collection, canvas) -> list[str]:
    """Capture cards read smaller than the canvas sends are set to the size that covers it, each leaf keeping its
    box. Returns their ids."""
    want = card_cover_size(canvas.output_size())
    grown = []
    for source in small_cards(collection, canvas):
        was = (int(source.settings.get("width", 1280)), int(source.settings.get("height", 720)))
        if was == want:
            continue
        source.settings = {**source.settings, "width": want[0], "height": want[1]}
        keep_leaf_boxes(collection, source.id, was, want)
        grown.append(source.id)
    return grown


def sharp_read_size(source, canvas, roomy: bool | None = None) -> tuple[int, int] | None:
    """The size a new camera leaf is better read at, so a picture fitted to the canvas isn't blown up soft (user
    2026-12-25: "make sure when resizing it does not blur or lose the quality"), or None to keep it. Only in Auto mode
    and when it reads smaller than the canvas sends: a capture card the size that covers the canvas (card_cover_size,
    full HD at most); a webcam the same, only on a computer with room to spare (more than 4 threads, 9 GB of memory):
    a 1080p webcam costs a light PC more to take in. The device answers with its nearest mode if it has no such one."""
    settings = source.settings or {}
    if getattr(source, "kind", "") != "camera" or settings.get("capture_mode") == "custom":
        return None
    out_w, out_h = canvas.output_size()
    w, h = int(settings.get("width", 1280) or 1280), int(settings.get("height", 720) or 720)
    fit = min(out_w / w, out_h / h)  # as it's fitted: a wide picture on a tall canvas only needs its width
    need_w, need_h = round(w * fit), round(h * fit)
    if w >= need_w and h >= need_h:
        return None
    card = is_capture_card(str(settings.get("name") or getattr(source, "name", "")))
    if not card and is_virtual(str(settings.get("name") or "")):
        return None  # another app's camera: its own size
    if not card:
        if roomy is None:
            roomy = _roomy()
        if not roomy:
            return None
    want = card_cover_size((need_w, need_h))
    return want if want != (w, h) and want[0] * want[1] > w * h else None


def _roomy() -> bool:
    try:
        import psutil

        from sprigcast.core import systems

        return systems.usable_threads() > 4 and psutil.virtual_memory().total / 2**30 >= 9
    except Exception:  # noqa: BLE001 (unknown: keep the light size)
        return False


def is_capture_card(name: str) -> bool:
    """A capture card (Elgato HD60 X, AVerMedia Live Gamer...): a console or second PC, not a face."""
    plain = _plain(name)
    return any(word in plain for word in _CAPTURE) and not is_virtual(name)


def real_camera(cameras: list[CameraDevice], virtual_name: str) -> CameraDevice | None:
    """The physical camera most likely behind a virtual one: a cam of the same brand first, never a
    capture card. None when there's no physical camera."""
    brand = _plain(virtual_name).split()[0] if virtual_name.strip() else ""
    best, best_score = None, 0
    for cam in cameras:
        plain = _plain(cam.name)
        if is_virtual(cam.name) or cam.name == OWN_CAMERA or any(w in plain for w in _NOT_A_CAMERA):
            continue
        score = 2 if "cam" in plain else 1
        score += 2 if brand and plain.split()[:1] == [brand] else 0
        if score > best_score:
            best, best_score = cam, score
    return best


def picked(settings: dict[str, Any]) -> bool:
    """A camera was picked: a Camera or Capture Card just added from + Add has neither name nor path yet."""
    return bool(str(settings.get("name") or "").strip() or str(settings.get("path") or "").strip())


def find_camera(name: str, path: str) -> CameraDevice | None:
    if not (name or "").strip() and not (path or "").strip():
        return None  # (Dew, build 18, C1) none picked opens none: never "the first camera", whatever lists it
    cameras = list_cameras()
    # Last, the name as Elgato spells it either way ("EƖgato" or "Elgato"): a garden saved or imported with one
    # still finds the camera listed with the other.
    for match in (lambda c: path and c.path == path, lambda c: c.name == name,
                  lambda c: bool(name) and _plain(c.name) == _plain(name)):
        found = next((c for c in cameras if match(c)), None)
        if found is not None:
            return found
    return None


MINUTE_LINE_S = 60.0  # how often a camera read by Python logs the rate it gives


_MODE_LINE = re.compile(r"(vcodec|pixel_format)=(\S+)\s+min s=(\d+)x(\d+) fps=([\d.]+)\s+max s=(\d+)x(\d+) fps=([\d.]+)")


def parse_dshow_modes(lines) -> list[tuple[str, str, int, int, float, float]]:
    """(kind, name, width, height, min fps, max fps) from FFmpeg's `list_options` output.

    Newer FFmpeg prints the format and its sizes on separate log lines, so they're read as one text.
    """
    modes = []
    for m in _MODE_LINE.finditer(" ".join(str(line).strip() for line in lines)):
        if m.group(3, 4) == m.group(6, 7):
            modes.append((m.group(1), m.group(2), int(m.group(3)), int(m.group(4)), float(m.group(5)),
                          float(m.group(8))))
    return modes


_ANY_MODE = re.compile(r"(?:(?:vcodec|pixel_format)=(\S+)|unknown compression type (0x[0-9A-Fa-f]+))?\s*"
                       r"min s=(\d+)x(\d+) fps=[\d.]+\s+max s=(\d+)x(\d+) fps=([\d.]+)")


def raw_modes_line(lines, limit: int = 24) -> str:
    """Everything a device's list holds, as it came, for the log: also what parse_dshow_modes leaves out (a format
    FFmpeg has no name for, a range of sizes). "nv12 2560x1440 60; 0x30313050 1920x1080 60; yuyv422 640x360-1920x1080
    60". No device name."""
    seen: list[str] = []
    for m in _ANY_MODE.finditer(" ".join(str(line).strip() for line in lines)):
        size = f"{m.group(3)}x{m.group(4)}"
        if m.group(3, 4) != m.group(5, 6):
            size += f"-{m.group(5)}x{m.group(6)}"
        entry = f"{m.group(1) or m.group(2) or 'unnamed'} {size} {float(m.group(7)):.4g}"
        if entry not in seen:
            seen.append(entry)
    more = f"; and {len(seen) - limit} more" if len(seen) > limit else ""
    return "; ".join(seen[:limit]) + more if seen else "nothing"


listing_errors: list[str] = []  # the last listing's error and captured lines, for memcheck
listing_lines: list[str] = []


def dshow_modes(name: str) -> list[tuple[str, str, int, int, float, float]]:
    """Ask DirectShow which formats, sizes and frame rates a camera offers (empty if it can't say)."""
    try:
        import av
        import av.logging as avlog
    except ImportError:
        return []
    # One camera at a time: the list comes as FFmpeg's log lines, and the capture takes every thread's. Two cameras
    # opening together at start had one take both lists and the other none (PC 2026-11-21: the HD60 X tried the
    # Streamfog camera's 35 modes on top of its own, and the Streamfog camera, with no list, came up in its own
    # mode, bgr24 at 30 fps, not nv12).
    with _listing_lock:
        old = avlog.get_level()
        listing_errors.clear()
        avlog.set_level(avlog.INFO)  # the list comes as log lines, which PyAV drops by default
        try:
            with avlog.Capture(False) as logs:  # FFmpeg may log from its own threads too
                try:
                    av.open(name, format="dshow", options={"list_options": "true"}).close()
                except Exception as exc:  # listing always "fails": there is nothing to open
                    listing_errors.append(str(exc))
        finally:
            avlog.set_level(old)
        listing_lines[:] = [str(entry[-1]) if isinstance(entry, tuple) else str(entry) for entry in logs]
        modes = parse_dshow_modes(listing_lines)
        if modes:
            _raw_listed[name] = raw_modes_line(listing_lines)
        return modes


_listing_lock = threading.Lock()


_listed: dict[str, list] = {}  # device name -> the modes it last listed (kept for when it lists none)
_raw_listed: dict[str, str] = {}  # device name -> its whole list as it came (raw_modes_line), for the log
_not_given: set[tuple[str, tuple[int, int]]] = set()  # (device, size): asked for though unlisted, and not given
_said_only_size: set[str] = set()  # cards whose one size was said in the log this run (_say_only_size)
_asked_nearest: dict[tuple[str, tuple[int, int]], tuple[int, int]] = {}  # (device, size) -> the listed size above it
NOT_GIVEN_KEY = "cameras/not_given"  # QSettings: "device|asked|nearest listed" a card refused, kept across runs


def _refused_before() -> set[str]:
    """What cards refused in earlier runs. The PC's HD60 X, fed 1440p, was asked for 720p and refused it on every
    start (2026-11-21 to 11-24): each refused ask builds and tears down the card's capture graph before it opens
    at 1440p. Kept with the listed size it fell back to, so a new input (a console at 1080p) is asked afresh."""
    try:
        from PySide6.QtCore import QSettings

        value = QSettings().value(NOT_GIVEN_KEY, [])
    except Exception:  # noqa: BLE001 - no settings (a test, a helper process): this run only
        return set()
    if isinstance(value, str):
        value = [value]
    return {str(v) for v in value or []}


def _refusal_key(device: str, asked: tuple[int, int], nearest: tuple[int, int]) -> str:
    return f"{device}|{asked[0]}x{asked[1]}|{nearest[0]}x{nearest[1]}"


def _remember_refusal(key: str) -> None:
    try:
        from PySide6.QtCore import QSettings

        known = _refused_before()
        if key not in known:
            QSettings().setValue(NOT_GIVEN_KEY, sorted(known | {key})[-40:])
    except Exception:  # noqa: BLE001, S110 - kept for this run all the same
        pass


LISTED_KEEP_S = 600.0  # a camera's list is asked for again after this long (or once it went away: forget_listed)
_listed_at: dict[str, float] = {}  # device name -> when it last listed its modes


def listed_modes(name: str) -> list:
    """The camera's modes, or the ones it listed last time when it lists none now (still closing, busy): a camera
    reopened came up in a different format each time on the PC (MJPEG, then NV12, then BGR, 2026-11-21) as the
    list it was opened from changed. A list from the last LISTED_KEEP_S is used again without asking: asking
    walks the device's whole list through FFmpeg, and on a garden switch it ran while the window was held 345 ms
    and everything waited 411 ms (Dew, build 14, 2026-12-15)."""
    if name in _listed and time.monotonic() - _listed_at.get(name, float("-inf")) < LISTED_KEEP_S:
        return _listed[name]
    modes = dshow_modes(name)
    if modes:
        _listed[name], _listed_at[name] = modes, time.monotonic()
        return modes
    return _listed.get(name, [])


def forget_listed(device_name: str) -> None:
    """A camera that went away (unplugged, a new device path) lists its modes afresh next time."""
    if not device_name:
        return
    for name in [n for n in _listed_at if n.endswith(f"={device_name}") or device_name in n]:
        _listed_at.pop(name, None)


def modes_line(modes) -> str:
    """Every size a camera offers with its formats and fastest rate, smallest first, for the log:
    "1920x1080 mjpeg/nv12 up to 60 fps; 2560x1440 nv12 up to 60 fps". A capture card may offer only the size of
    the signal it is fed (the PC's HD60 X fed 1440p, 2026-11-21): the log then shows there was no smaller mode to
    ask for."""
    by_size: dict[tuple[int, int], tuple[set, float]] = {}
    for m in modes:
        formats, fastest = by_size.setdefault((m[2], m[3]), (set(), 0.0))
        formats.add(str(m[1]))
        by_size[(m[2], m[3])] = (formats, max(fastest, float(m[5])))
    if not by_size:
        return "no list of modes"
    return "; ".join(f"{w}x{h} {'/'.join(sorted(formats))} up to {fastest:.4g} fps"
                     for (w, h), (formats, fastest) in sorted(by_size.items(), key=lambda kv: kv[0][0] * kv[0][1]))


RATE_LIMIT = 1_001_000  # FFmpeg keeps a rate's two numbers only up to this (av_parse_video_rate)


def _rate(value: float) -> str:
    """A frame rate for FFmpeg's dshow, which matches a mode by its frame interval (100 ns units).

    A camera listed at fps=59.9999 (the Elgato Virtual Camera) has an interval of 166667; "60" and
    "59.9999" both reach dshow as 166666, which it refused, so the camera fell back to its default
    mode (YUYV, a third more data than its NV12). Whole rates stay as they are; others are written
    as the smallest fraction whose interval, den * 10^7 / num cut to a whole number, is the camera's.

    The interval written out, "10000000/166667", doesn't do it: FFmpeg first fits the rate into numbers
    no larger than RATE_LIMIT, 1000018/16667, which is 166666 again. Every camera refused it, and one
    listing 30 to 59.9999 fps came up at its own 30 when 60 was asked (PC 2026-11-21, the Streamfog camera).
    """
    if value == round(value):
        return str(round(value))
    interval = max(1, round(10_000_000 / value))
    for den in range(1, 20_001):
        num = den * 10_000_000 // interval
        if 0 < num <= RATE_LIMIT and den * 10_000_000 // num == interval:
            return f"{num}/{den}"
    return f"10000000/{interval}"


_FORMAT_ORDER = {"mjpeg": 0, "nv12": 1, "yuyv422": 2}  # least data per frame first


def choose_modes(modes, w: int, h: int, fps: int) -> list[dict[str, str]]:
    """dshow options to try, best first.

    At the size asked if the camera has it, else the smallest size above it (frames are shrunk to the
    size asked as they arrive), else whatever it has. Within that: the rate asked before faster ones
    (extra frames are skipped later), and MJPEG before NV12 before other raw formats.
    """
    usable = [m for m in modes if m[0] == "pixel_format" or m[1] == "mjpeg"]
    sizes = sorted({(m[2], m[3]) for m in usable}, key=lambda s: s[0] * s[1])
    size = ((w, h) if (w, h) in sizes else next((s for s in sizes if s[0] >= w and s[1] >= h), None)
            or (sizes[-1] if sizes else None))
    at_size = [m for m in usable if (m[2], m[3]) == size]
    exact = [m for m in at_size if m[4] - 0.01 <= fps <= m[5] + 0.01]
    others = sorted((m for m in at_size if m not in exact), key=lambda m: (m[5] < fps, abs(m[5] - fps)))
    out: list[dict[str, str]] = []
    def exact_rate(m) -> str:  # the rate asked when the mode really covers it, else the mode's own nearest
        return str(fps) if m[4] <= fps <= m[5] else _rate(min(max(fps, m[4]), m[5]))

    # A mode only faster than asked (the Facecam MK.2 lists 1080p raw at 120 only) is asked for the rate wanted
    # first: many drivers honour a slower one, and reading 120 to keep 60 cost about 14% of a core all session
    # (PC, 0.6 build 5). Its own rate follows if it refuses (the engine tries the next one).
    near = any(fps < m[5] < fps * 1.5 for m in others)  # a listed rate close above: that one first, as before
    slower = [] if exact or near else [m for m in others if m[5] >= fps * 1.5]
    for group, rate in ((exact, exact_rate), (slower, lambda m: str(fps)), (others, lambda m: _rate(m[5]))):
        for m in sorted(group, key=lambda m: _FORMAT_ORDER.get(m[1], 9)):
            option = {"video_size": f"{size[0]}x{size[1]}", "framerate": rate(m)}
            option["vcodec" if m[0] == "vcodec" else "pixel_format"] = m[1]
            if option not in out:
                out.append(option)
    # Some cameras (the Elgato Virtual Camera) refuse every frame rate asked of them, even their own
    # listed interval, yet open in a listed size and format when no rate is asked: try those next,
    # so NV12 still beats the camera's default YUYV.
    for option in list(out):
        plain = {k: v for k, v in option.items() if k != "framerate"}
        if plain not in out:
            out.append(plain)
    return out


def asked_first(modes, w: int, h: int, fps: int, device: str = "") -> list[dict[str, str]]:
    """dshow options that ask for the size wanted itself, to try before choose_modes' when the list's nearest size
    is bigger: a capture card can give sizes its list doesn't show us. The PC's HD60 X, fed 1440p, listed
    2560x1440 alone (2026-11-21) and every picture was taken in at 1440p and shrunk for a 720p source, though
    Elgato says the card sends 1080p and 720p for that input. FFmpeg matches the size against everything the
    device offers, also formats it has no name for and ranges of sizes, which parse_dshow_modes leaves out. A
    device that refuses, or opens at another size, isn't asked again: this run (_not_given) nor later ones while
    its list stays the same (_refused_before)."""
    usable = [m for m in modes if m[0] == "pixel_format" or m[1] == "mjpeg"]
    sizes = sorted({(m[2], m[3]) for m in usable}, key=lambda s: s[0] * s[1])
    nearest = next((s for s in sizes if s[0] >= w and s[1] >= h), None)
    if (w, h) in sizes or nearest is None or (device, (w, h)) in _not_given:
        return []
    if _refusal_key(device, (w, h), nearest) in _refused_before():
        _not_given.add((device, (w, h)))
        return []
    _asked_nearest[(device, (w, h))] = nearest
    # Always with a rate (never the device's own for that size, which may be slower than asked): the rate asked,
    # then the listed size's own nearest (59.9999 as its exact interval).
    near = [m for m in usable if (m[2], m[3]) == nearest and m[4] - 0.01 <= fps <= m[5] + 0.01]
    rates = [str(fps)]
    rates += [r for r in dict.fromkeys(_rate(min(max(fps, m[4]), m[5])) for m in near) if r not in rates]
    return [{"video_size": f"{w}x{h}", "framerate": rate, "pixel_format": fmt}
            for rate in rates for fmt in ("nv12", "yuyv422")]


def custom_modes(settings: dict[str, Any], modes) -> list[dict[str, str]]:
    """The device's own mode the person picked (Custom device mode: size, rate, format), tried before anything
    SprigCast would choose; the pictures are still shrunk to the source's size. With no format picked, each the
    device lists at that size, least data first. Empty when it's off."""
    if settings.get("capture_mode") != "custom":
        return []
    size = settings.get("capture_size") or ()
    if len(size) != 2:
        return []
    w, h = int(size[0]), int(size[1])
    fps = int(settings.get("capture_fps") or settings.get("fps", 30))
    fmt = str(settings.get("capture_format") or "")
    listed = [m for m in modes if (m[2], m[3]) == (w, h) and (m[0] == "pixel_format" or m[1] == "mjpeg")]
    formats = [fmt] if fmt else sorted({m[1] for m in listed}, key=lambda f: _FORMAT_ORDER.get(f, 9)) or [""]
    out = []
    for f in formats:
        near = [m for m in listed if m[1] == f]
        # The rate asked when the device's range covers it, else its own nearest (59.9999 as its exact interval).
        # Its own comes first: a card listing 59.9999 has no 60, and the PC's was asked for 60 and said no at every
        # opening, 27 times in a day (2026-12-31).
        rates = [str(fps)] if not near or any(m[4] <= fps <= m[5] for m in near) else []
        rates += [r for r in dict.fromkeys(_rate(min(max(fps, m[4]), m[5])) for m in near) if r not in rates]
        if str(fps) not in rates and any(m[4] - 0.01 <= fps <= m[5] + 0.01 for m in near):
            rates.append(str(fps))
        for rate in rates:
            option = {"video_size": f"{w}x{h}", "framerate": rate}
            if f:
                option["vcodec" if f == "mjpeg" else "pixel_format"] = f
            if option not in out:
                out.append(option)
    return out


def not_given(device: str, asked: tuple[int, int], got: tuple[int, int] | None) -> bool:
    """Remember that a device asked for an unlisted size (asked_first) gave another one, so it isn't asked again
    this run. True the first time, for one log line."""
    if not got or tuple(got) == tuple(asked) or (device, tuple(asked)) in _not_given:
        return False
    _not_given.add((device, tuple(asked)))
    nearest = _asked_nearest.get((device, tuple(asked)))
    if nearest:
        _remember_refusal(_refusal_key(device, tuple(asked), nearest))
    return True


OTHER_SIZES = 3  # sizes tried after the best one is refused, before the camera's own mode


def other_modes(modes, w: int, h: int, fps: int, tried: list[dict[str, str]]) -> list[dict[str, str]]:
    """What to try when every mode of choose_modes is refused, before the camera's own mode: its other sizes, the
    next bigger one first, then the biggest below, then the rest. The PC's HD60 X with no signal (2026-11-21) refused the size
    asked and came up in its own mode, 32 MB a picture: SprigCast held 1.1 GB more and a fifth of a core just
    took the pictures in."""
    usable = [m for m in modes if m[0] == "pixel_format" or m[1] == "mjpeg"]
    sizes = sorted({(m[2], m[3]) for m in usable}, key=lambda s: s[0] * s[1])
    done = {option.get("video_size") for option in tried}
    left = [s for s in sizes if f"{s[0]}x{s[1]}" not in done]
    above = [s for s in left if s[0] >= w and s[1] >= h]
    below = [s for s in reversed(left) if s not in above]
    order = above[:1] + below[:1] + above[1:] + below[1:]  # (a far bigger one is a lot of data to take in)
    out: list[dict[str, str]] = []
    for size in order[:OTHER_SIZES]:
        out += [option for option in choose_modes([m for m in usable if (m[2], m[3]) == size], *size, fps)
                if option not in out]
    return out


_BYTES_PER_PIXEL = {"nv12": 1.5, "yuyv422": 2.0, "mjpeg": 0.3}  # mjpeg: compressed, roughly


RTBUF_BYTES, RTBUF_MOST, RTBUF_PICTURES = 16_000_000, 64_000_000, 6


def rtbuf_size(option: dict[str, str]) -> str:
    """dshow's rtbufsize for a mode: room for RTBUF_PICTURES raw pictures, 16 MB at least and 64 MB at most. At 16 MB
    a 2560x1440 card had room for two pictures (7.4 MB each as yuyv422) and dropped one whenever reading paused a
    moment: "real-time buffer too full (69% of 16000000)" on the user's HD60 X, 2026-11-27. Small modes keep 16 MB
    (light PCs). The engine does the same (native/core/src/media.cpp rtbuf_size)."""
    try:
        w, h = (int(v) for v in str(option.get("video_size", "")).split("x"))
    except ValueError:
        return str(RTBUF_BYTES)
    return str(max(RTBUF_BYTES, min(RTBUF_MOST, w * h * 2 * RTBUF_PICTURES)))


def mode_cost(option: dict[str, str], fps: int) -> float:
    """Roughly how many bytes a second a dshow option takes in (copied, converted, shrunk)."""
    w, h = (int(v) for v in option["video_size"].split("x"))
    fmt = option.get("pixel_format") or option.get("vcodec", "")
    num, _, den = option.get("framerate", str(fps)).partition("/")
    rate = float(num) / float(den) if den else float(num)
    return w * h * _BYTES_PER_PIXEL.get(fmt, 3.0) * rate


def plain_mode(option: dict[str, str]) -> str:
    """e.g. "1920 x 1080 at 60 fps (NV12)"."""
    w, h = option["video_size"].split("x")
    fmt = (option.get("pixel_format") or option.get("vcodec", "")).upper().replace("YUYV422", "YUY2")
    if "framerate" not in option:
        return f"{w} x {h} at its own rate ({fmt})" if fmt else f"{w} x {h} at its own rate"
    num, _, den = option["framerate"].partition("/")
    rate = round(float(num) / float(den) if den else float(num))
    return f"{w} x {h} at {rate} fps ({fmt})" if fmt else f"{w} x {h} at {rate} fps"


def shrunk_size(src: tuple[int, int], want: tuple[int, int]) -> tuple[int, int] | None:
    """The size to shrink camera frames to so they fit `want` (aspect kept, even numbers), or None."""
    scale = min(want[0] / src[0], want[1] / src[1])
    if scale >= 0.95:
        return None
    return max(2, round(src[0] * scale / 2) * 2), max(2, round(src[1] * scale / 2) * 2)


PACKS_AS_IS = ("yuv420p", "yuvj420p", "nv12")  # pixel formats media.pack_i420 takes without a conversion
PLANAR = not os.environ.get("SPRIGCAST_CAMERA_RGB")  # escape hatch: BGR from the CPU, as before


def camera_picture(frame, target: tuple[int, int] | None) -> tuple[np.ndarray, str, tuple[int, int]]:
    """A decoded camera frame for the GPU: (array, channel_order, picture size).

    The camera's own YUV planes go up as they are (4:2:0, like video files: see media.pack_i420) and the
    GPU turns them into colour, so the CPU no longer converts each frame to BGR. That is half the bytes to
    copy and upload (1080p: 3 MB a frame instead of 6) and most of the camera's CPU time.
    """
    w, h = target or (frame.width, frame.height)
    if PLANAR and w % 2 == 0 and h % 2 == 0:
        from sprigcast.sources.media import pack_i420

        name = frame.format.name
        full = name.startswith("yuvj") or int(getattr(frame, "color_range", 0) or 0) == 2
        # 4:2:0 the camera already sends (NV12 raw, or MJPEG's yuvj420p) is packed as it is: converting it to
        # yuv420p first was one more whole-picture pass and copy per frame (1080p60: 180 MB a second) for nothing.
        if name not in PACKS_AS_IS or (frame.width, frame.height) != (w, h):
            # MJPEG decodes to full-range YUV: keep that range rather than squeeze it (it's labelled below).
            frame = reformat(frame, width=w, height=h, format="yuv420p", interpolation="BILINEAR",
                             **({"src_color_range": 2, "dst_color_range": 2} if full else {}))
        packed = pack_i420(frame, (w, h))
        if packed is not None:
            array, order = packed
            if full and order.endswith("/tv"):
                order = order[:-3] + "/pc"
            return array, order, (w, h)
    picture = picture_array(frame, format="bgr24", **({"width": w, "height": h, "interpolation": "BILINEAR"}
                                                      if target else {}))
    return picture, "BGR", (picture.shape[1], picture.shape[0])


def mirror_picture(frame: np.ndarray, order: str, size: tuple[int, int]) -> np.ndarray:
    """Flip a camera picture left to right, whether BGR or packed 4:2:0 planes (Y, then U | V rows)."""
    if not order.startswith("I420"):
        return np.ascontiguousarray(frame[:, ::-1])
    w, h = size
    cw, ch = w // 2, h // 2
    out = np.empty_like(frame)
    out[:h] = frame[:h, ::-1]
    out[h:h + ch, :cw] = frame[h:h + ch, :cw][:, ::-1]
    out[h:h + ch, cw:] = frame[h:h + ch, cw:][:, ::-1]
    if frame.shape[0] > h + ch:
        out[h + ch:] = frame[h + ch:, ::-1]
    return out


def _mode_of(settings: dict[str, Any]) -> tuple[int, int, int]:
    return int(settings.get("width", 1280)), int(settings.get("height", 720)), int(settings.get("fps", 30))


class _Feed:
    """One open camera, shared by every camera source set to the same device, whatever mode each asks for.

    Two sources showing the same webcam (a wide shot in one scene, a cropped one in another) used to
    open the device twice: two capture threads, two decoders, two sets of frames. Now they subscribe
    to one feed and each gets the same frame. Sources of one device in different modes shared nothing
    either: the PC's Gameplay bloom (2026-11-21) had the HD60 X saved at 1080p60 and at 720p30, so it
    was opened twice; the second open was refused every mode the device offers while the first ran
    ("Could not set video options" 15 times) and came up in its own mode, and SprigCast went from 10%
    to 24% of the PC. Now the feed opens the device once, in the biggest size and fastest rate any of
    its sources asks for (see widen), and each source shows that picture at its own size.
    """

    def __init__(self, feed_id: str, settings: dict[str, Any]):
        self.id = feed_id  # for log lines: the first source that asked for it
        self.settings = dict(settings)
        self.subscribers: list[CameraSource] = []
        self.backend = ""  # "FFmpeg" or "OpenCV" once a camera opened: memcheck reports it
        self.modes_seen: list = []  # what DirectShow said the camera offers (for memcheck)
        self.opened_with: dict | None = None  # the dshow options that worked
        self.open_errors: list[str] = []  # why the other options didn't (for memcheck)
        self.status = "starting"
        self._stop = threading.Event()
        self._restart = threading.Event()
        self._thread: threading.Thread | None = None
        # With the native engine its own player reads the camera (sprigcore.use_native_camera): render/engine.py
        # hands it to the engine, and no picture passes through Python. None while Python reads it.
        self.player: sprigcore.MediaPlayer | None = None
        self._engine_refused = False  # the engine's player couldn't: Python reads it from now on
        self.picture: tuple[int, int] | None = None  # the size the engine's player plays (its own mode's, at times)
        self.given: tuple[int, int] | None = None  # the size the device really delivers, before it is fitted
        self.hdr: int | None = None  # tagged HDR (core/hdr_follow.py PQ, HLG) or 0; None until a picture comes

    def start(self, after: "_Feed | None" = None) -> None:
        """after: the same camera still closing after a sleep(); this feed opens it once that's done."""
        self._thread = threading.Thread(target=self._run, args=(after,), name=f"camera-{self.id}", daemon=True)
        self._thread.start()

    def stop(self, wait: bool = True) -> None:
        self._stop.set()
        self._restart.set()
        if wait:
            self.join()

    def join(self) -> None:
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)

    def retune(self, settings: dict[str, Any]) -> None:
        """New device or mode for the same (only) subscriber: close and reopen on the capture thread. Only the
        mirror changed, the engine's player flips its next pictures without reopening."""
        same = {k: v for k, v in settings.items() if k != "mirror"} == {
            k: v for k, v in self.settings.items() if k != "mirror"}
        self.settings = dict(settings)
        player = self.player
        if same and player is not None:
            try:
                player.set_mirror(bool(settings.get("mirror")))
                return
            except sprigcore.NativeError:
                pass
        self._restart.set()

    def delay(self) -> float:
        """The longest Video delay its sources ask for, in seconds: the engine's player holds one picture stream for
        all of them."""
        return max((delay_of(s.settings) for s in list(self.subscribers)), default=delay_of(self.settings))

    def _apply_delay(self, player=None, fresh: bool = True) -> None:
        """fresh: a newly opened player (told even 0); else only a change is told."""
        player = player or self.player
        if player is None:
            return
        seconds = self.delay()
        was = getattr(self, "_delay_set", 0.0)
        if not fresh and seconds == was:
            return
        if seconds != was:
            log.info("%s: pictures held back %d ms (Video delay)", self.id, round(seconds * 1000))
        self._delay_set = seconds
        try:
            player.set_delay(seconds)
        except (sprigcore.NativeError, AttributeError) as exc:
            log.info("%s: the engine can't hold this camera back: %s", self.id, exc)

    # Capture thread ------------------------------------------------------------------

    def _mode(self) -> tuple[int, int, int]:
        return _mode_of(self.settings)

    def widen(self) -> bool:
        """Grow the mode to the biggest size and fastest rate its sources ask for, reopening the camera if that
        grew (never shrinks while shared: a source going to sleep and back would reopen it each time)."""
        w, h, fps = self._mode()
        modes = [_mode_of(s.settings) for s in list(self.subscribers)]
        big = max([(w, h, fps), *modes], key=lambda m: m[0] * m[1])
        want = (big[0], big[1], max([fps, *(m[2] for m in modes)]))
        if want == (w, h, fps):
            return False
        log.info("%s: one camera for %d sources, now opened at %dx%d %d fps (was %dx%d %d fps)",
                 self.id, len(modes), *want, w, h, fps)
        self.settings = {**self.settings, "width": want[0], "height": want[1], "fps": want[2]}
        self._restart.set()
        return True

    def _run(self, after: "_Feed | None" = None) -> None:
        if after is not None:
            after.join()  # here, not on the render thread: waiting there froze the picture
        while not self._stop.is_set():
            self._restart.clear()
            device = find_camera(str(self.settings.get("name", "")), str(self.settings.get("path", "")))
            if device is not None and not self._engine_refused and sprigcore.use_native_camera():
                self._run_engine(device)
                if not self._engine_refused:
                    continue  # stopped, retuned, or the engine's player gave up on this camera
            opened = device is not None and (self._run_ffmpeg(device) or self._run_opencv(device))
            if self._stop.is_set() or self._restart.is_set():
                continue
            if not opened:
                picked = self.settings.get("name") or self.settings.get("path")
                if device is None:  # a Video Capture just added from + Add has none picked yet
                    self.status = "camera not found, retrying" if picked else "no camera picked"
            self._restart.wait(RETRY_SECONDS)

    def _deliver(self, frame: np.ndarray, order: str = "BGR", size: tuple[int, int] | None = None,
                 full: tuple[int, int] | None = None) -> None:
        """full: the picture's size before it was made smaller for being shown small (sources keep it)."""
        frame = np.ascontiguousarray(frame)
        for source in list(self.subscribers):
            source._receive(frame, order, size, full)

    def shrink(self) -> float:
        """The least any source of this camera may be shrunk (one shown big keeps it full size for all). A source
        asking a smaller mode than the feed's is already that much smaller. So is every source when the camera
        came up bigger than any asked: the PC's HD60 X (2026-11-21) took none of its listed modes and opened in its
        own, and its full-size pictures (32 MB each) were made and kept for sources laid out at 1080p and 720p:
        SprigCast held 1.1 GB more on that bloom."""
        width = max(1, self._mode()[0], (getattr(self, "picture", None) or (0, 0))[0])
        return max((min(1.0, getattr(s, "shrink", 1.0) * min(1.0, _mode_of(s.settings)[0] / width))
                    for s in list(self.subscribers)), default=1.0)

    # The engine's own player (SPRIGCAST_ENGINE=native) ----------------------------------

    def _run_engine(self, device: CameraDevice) -> None:
        """Read the camera in the engine's player until stopped or retuned. It reopens an unplugged or busy camera
        by itself every 2 s; if it can't be made at all, or faults, Python reads the camera instead."""
        w, h, fps = self._mode()
        from sprigcast.core.memory_map import MAP_GAP_S, around_encoder

        # The memory map before it opens and 10 s after: the first camera bloom added ~0.95 GB of commit outside
        # the heaps that hiding the camera never gave back (PC 2026-11-24), with nothing tying a block to a camera.
        if self.id not in _mapped:  # once a run per camera: a camera reopened again and again isn't a flood
            _mapped.add(self.id)
            # (spaced like the memory line's maps: each garden's camera opened at its first switch, and the walk
            # was busy in three of Dew's four 1.4-2.6 s waits on build 14)
            around_encoder(f"camera {self.id}", gap_s=MAP_GAP_S)
        try:
            format_name, choices = _engine_choices(self, device)
            player = sprigcore.MediaPlayer(playing=True)
        except (sprigcore.NativeError, OSError) as exc:
            log.info("%s: the engine can't read cameras (%s); Python reads it", self.id, exc)
            self._engine_refused = True
            return
        try:
            player.set_picture("", (w, h))  # a camera bigger than the mode asked for is shrunk while decoding
            player.set_device(format_name, choices, fps, bool(self.settings.get("mirror")))
            self._apply_delay(player)
        except sprigcore.NativeError as exc:
            player.close()
            log.info("%s: the engine can't read this camera (%s); Python reads it", self.id, exc)
            self._engine_refused = True
            return
        self.backend = "Engine (FFmpeg)"
        self.opened_with = None
        log.info("%s: the engine reads %r", self.id, device.name)
        log.info("%s: asked for %dx%d at %d fps; the camera offers %s", self.id, w, h, fps, modes_line(self.modes_seen))
        self.player = player
        rate = CameraRate(f"{self.id}: {device.name!r}", _asked_rate(choices, fps))
        watch = self._signal_watch()
        lost = None  # what the engine said when the camera went (the log says when it comes back)
        lost_at = 0.0
        opened = False  # a Mac camera that never opens is most often one macOS hasn't been allowed to share
        began = time.monotonic()
        try:
            while not (self._stop.is_set() or self._restart.is_set()):
                info = player.info()
                if info.faulted:
                    log.warning("%s: the engine's camera reader faulted; Python reads it", self.id)
                    self._engine_refused = True
                    break
                text = info.status_text
                if text == "ok" and info.width > 0:
                    opened = True
                    self.status = f"capturing {info.width}x{info.height}"
                    self.picture = (info.width, info.height)
                    given = (getattr(info, "given_width", 0), getattr(info, "given_height", 0))
                    self.given = given if min(given) > 0 else self.picture
                    self.hdr = int(getattr(info, "hdr", 0))  # core/hdr_follow.py
                    # Which reads it: SprigCast's own reader (Windows, raw pictures) or FFmpeg's input (MJPEG, and
                    # whatever the own one can't open). Shown in reports and memcheck.
                    self.backend = "Engine (SprigCast reader)" if getattr(info, "reader", 0) == 2 else "Engine (FFmpeg)"
                    _note_capture(self, device.name)
                    rate.look(time.monotonic(), int(getattr(info, "decoded", 0)))
                    if getattr(self, "asked_first", None):
                        if not_given(device.name, (w, h), self.given):
                            log.info("%s: asked the camera for %dx%d though its list doesn't show it: it sends %dx%d. "
                                     "Its whole list: %s", self.id, w, h, *self.given,
                                     getattr(self, "raw_listed", "not kept"))
                        elif tuple(self.given) == (w, h) and not getattr(self, "_said_given", False):
                            self._said_given = True
                            log.info("%s: the camera sends %dx%d when asked, though its list doesn't show that "
                                     "size. Its whole list: %s", self.id, w, h, getattr(self, "raw_listed", "not kept"))
                    self._say_only_size(device.name, w, h)
                    for source in list(self.subscribers):
                        source._size = source.fit(self.picture)
                    if lost is not None:
                        log.info("%s: %r is back (%dx%d)", self.id, device.name, info.width, info.height)
                        lost = None
                elif text not in ("ok", "starting"):
                    if (not opened and format_name == "v4l2"
                            and time.monotonic() - began > LINUX_ENGINE_GIVE_UP_S):
                        # SprigCast's own V4L2 reader takes MJPEG and the usual raw formats; a camera it can't
                        # open (an odd format) is read by Python's reader (OpenCV) as before.
                        log.info("%s: the engine couldn't open %r (%s); Python reads it", self.id, device.name, text)
                        self._engine_refused = True
                        break
                    # A camera the engine says isn't answering (an open stuck in macOS) keeps that text; "allow the camera" would
                    # send the streamer to the wrong place.
                    answering = "isn't answering" in text
                    self.status = text if opened or answering or sys.platform != "darwin" else _mac_refused(device.name)
                    if lost is None:
                        log.warning("%s: %r went away: %s", self.id, device.name, text)
                        lost_at = time.monotonic()
                    lost = text
                    if time.monotonic() - lost_at > LOST_LOOK_AGAIN_S:
                        # Unplugged and back, a card can come back under a new device path with other modes: the
                        # engine kept trying the old ones and the PC's HD60 X stayed black for 12 min until SprigCast
                        # restarted (row 131, 2026-11-29). Look the camera up again and choose its modes afresh.
                        log.info("%s: %r still gone after %d s: looking it up again", self.id, device.name,
                                 LOST_LOOK_AGAIN_S)
                        forget_refusals(device.name)
                        forget_listed(device.name)
                        forget_listed(device.path)
                        self._restart.set()
                        break
                player.set_shrink(self.shrink())
                self._apply_delay(player, fresh=False)  # a source's Video delay changed, or a source came or went
                if self._signal_came(player, w, h, watch):
                    if time.monotonic() - began < CARD_STARTS_S:
                        log.info("%s: %r was dark for a moment as it started; it stays open", self.id, device.name)
                        continue
                    log.info("%s: %r was given a signal: opened again to read its sizes afresh", self.id, device.name)
                    forget_refusals(device.name)
                    forget_listed(device.name)  # (else the list it opened from is used again: LISTED_KEEP_S)
                    forget_listed(device.path)
                    self._sizes_at_signal = self._sizes()
                    self._restart.set()
                    break
                self._restart.wait(0.25)
        finally:
            self.player = None  # the render thread lets go of it; the engine keeps it until then
            player.close()

    def _say_only_size(self, device: str, w: int, h: int) -> None:
        """Once a run per card: it offers apps one size, bigger than asked. The PC's HD60 X (2026-11-24) offered only
        2560x1440 with Input EDID mode Merged (taken from the 1440p monitor on its HDMI out); fed 1080p by a PS5 it
        showed Elgato's "does not support upscaling" screen until Elgato Studio's EDID mode was set to Internal."""
        given = self.given or (0, 0)
        sizes = {(m[2], m[3]) for m in self.modes_seen}
        if len(sizes) != 1 or (given[0] <= w and given[1] <= h) or device in _said_only_size:
            return
        _said_only_size.add(device)
        # Only what is known: the size, and that shrinking it costs CPU. The user's HD60 X stays at 2560x1440 with EDID
        # Internal and the PS5 set to 1080p (user 2026-12-03), so neither is named as a fix.
        log.info("%s: %r offers apps only %dx%d; it is shrunk to %dx%d as it's read, which costs CPU. (Only if its "
                 "picture shows the card's upscaling error: an Elgato card's Input EDID mode set to Internal in Elgato "
                 "Studio fixes that.)", self.id, device, *given, w, h)

    def _sizes(self) -> frozenset:
        return frozenset((m[2], m[3]) for m in self.modes_seen)

    def _signal_watch(self) -> SignalWatch:
        """A fresh watch for this open, ended at once when the card was opened again for a signal and its list
        didn't change: a card on its own "NO SIGNAL" picture went black, then lit, every 6.4 s, and was opened
        again each time (PC 2026-11-24, 1,218 times in a day)."""
        watch = SignalWatch()
        sizes = self._sizes()
        if sizes and sizes == getattr(self, "_sizes_at_signal", None):
            watch.ended = True
        return watch

    def _signal_came(self, player, w: int, h: int, watch: SignalWatch) -> bool:
        """Only for a camera that lists one size and came up bigger than asked (a capture card whose list, read with
        no signal, had nothing smaller): a look at its picture now and then, see SignalWatch."""
        given = self.given or (0, 0)
        one_size = len({(m[2], m[3]) for m in self.modes_seen}) <= 1  # a card mirroring its input; not a webcam
        if not one_size or given[0] <= w and given[1] <= h or not watch.due(time.monotonic()):
            return False
        try:
            light = picture_light(player.video_frame())
        except Exception:  # noqa: BLE001 - a look, never in the way
            return False
        return light is not None and watch.look(*light)

    # FFmpeg (PyAV) DirectShow: the default ---------------------------------------------

    def _open_ffmpeg(self, device: CameraDevice):
        """Open the camera through FFmpeg's DirectShow input, or None if that isn't possible."""
        try:
            import av
        except ImportError:
            return None
        if sys.platform == "darwin":
            return self._open_avfoundation(device)
        if "dshow" not in av.formats_available:
            return None
        w, h, fps = self._mode()
        names = [f"video=@device_pnp_{device.path}"] if device.path.startswith("\\\\?\\") else []
        names.append(f"video={device.name}")
        # The camera's own list of modes first: it says exactly which format gives the size and rate
        # asked for (MJPEG is ~10x less data than raw frames; a raw mode at 30 fps beats one at 120).
        listed = []
        self.open_errors = []
        for name in names:
            self.modes_seen = listed_modes(name)
            listed = choose_modes(self.modes_seen, w, h, fps)
            if self.modes_seen:
                break
        custom = custom_modes(self.settings, self.modes_seen)
        early = [] if custom else asked_first(self.modes_seen, w, h, fps, device.name)
        modes = [*custom, *early, *listed,  # then guesses, from strict to loose
                 {"video_size": f"{w}x{h}", "framerate": str(fps), "vcodec": "mjpeg"},
                 {"video_size": f"{w}x{h}", "framerate": str(fps)},
                 {"video_size": f"{w}x{h}"},  # e.g. a camera whose 60 is really 59.94: its own rate, paced below
                 *other_modes(self.modes_seen, w, h, fps, listed),
                 {}]
        for name in names:
            for mode in modes:
                try:
                    container = av.open(name, format="dshow", options={**mode, "rtbufsize": rtbuf_size(mode)})
                except Exception as exc:  # busy, mode not supported, name not found, ...
                    log.debug("%s: dshow %s %s failed: %s", self.id, name, mode, exc)
                    self.open_errors.append(f"{name[:24]}… {mode}: {exc}")
                    continue
                log.info("%s: opened %s with %s", self.id, name, mode or "the camera's default mode")
                if not mode and self.open_errors:  # say why its own modes didn't open
                    log.info("%s: modes offered %s; tried first: %s", self.id, self.modes_seen[:4], self.open_errors[:2])
                self.opened_with = mode
                _note_capture(self, device.name)
                if early and mode not in early and not_given(device.name, (w, h), (0, 0)):
                    log.info("%s: asked the camera for %dx%d though its list doesn't show it: refused. Its whole "
                             "list: %s", self.id, w, h,
                             next((_raw_listed[n] for n in names if n in _raw_listed), "not kept"))
                return container
        log.info("%s: FFmpeg couldn't open %r, trying OpenCV", self.id, device.name)
        return None

    def _open_avfoundation(self, device: CameraDevice):
        """A Mac camera through FFmpeg's AVFoundation input (sources/avfoundation.py), or None."""
        from sprigcast.sources import avfoundation

        if not avfoundation.available():
            return None
        w, h, fps = self._mode()
        self.open_errors = []
        container = avfoundation.open_camera(device.name, w, h, fps, self.open_errors)
        if container is None and avfoundation.is_phone_screen(device.name):
            log.info("%s: the iPhone screen didn't open (unlocked? trusted this Mac?): %s", self.id,
                     self.open_errors[:2])
            self.status = "iPhone not available: plug it in, unlock it and tap Trust This Computer"
            return None
        if container is None:
            log.info("%s: the Mac camera %r didn't open (if macOS hasn't been allowed to share it, turn SprigCast on "
                     "in System Settings, Privacy & Security, Camera): %s", self.id, device.name, self.open_errors[:2])
            self.status = "camera not available: allow SprigCast in System Settings, Privacy & Security, Camera"
            return None
        self.opened_with = {}
        _note_capture(self, device.name)
        return container

    def _run_ffmpeg(self, device: CameraDevice) -> bool:
        container = self._open_ffmpeg(device)
        if container is None:
            return False
        try:
            stream = container.streams.video[0]
            # FFmpeg's default is a decoder thread per CPU core, each holding its own full-size frames
            # (tens of MB on a 16-core PC). One thread decodes 1080p60 MJPEG in a few ms per frame.
            stream.codec_context.thread_count = 1
            self.backend = f"FFmpeg, {stream.codec_context.name} {stream.codec_context.pix_fmt or ''}".strip()
            rate = stream.average_rate or stream.base_rate
            fps = f" @ {float(rate):.0f}" if rate else ""
            self.status = f"capturing {stream.codec_context.width}x{stream.codec_context.height}{fps}"
            # Cameras that only offer a faster mode (a Facecam at 120 fps) are paced down to the fps you
            # chose. MJPEG and raw frames stand alone, so the extra ones are skipped before decoding.
            skippable = stream.codec_context.name in ("mjpeg", "rawvideo")
            wanted = max(1, self._mode()[2])
            gap, last = 0.95 / wanted, 0.0
            if skippable and rate and float(rate) > wanted * 1.1:
                self.status += f", using {wanted}"
            # A camera bigger than the size you chose (it offers nothing smaller) is shrunk as each frame
            # is converted: less to copy, keep in memory and send to the GPU.
            target = shrunk_size((stream.codec_context.width, stream.codec_context.height), self._mode()[:2])
            if target is not None:
                self.status += f", shrunk to {target[0]}x{target[1]}"
            from sprigcast.sources import avfoundation

            stopped = lambda: self._stop.is_set() or self._restart.is_set()  # noqa: E731
            # "Nothing yet" (EAGAIN) between frames isn't an unplugged camera: a Mac's built-in one said so
            # every 3 s (row 121).
            # A line a minute with the rate the camera really gave, as the engine's own camera reader logs: the
            # Mac's built-in camera, read here, had none (Mac build 36, row 214).
            minute_at, came, shown = time.monotonic(), 0, 0
            said_rate, said_at = -100.0, 0.0  # the rate last said, and when
            for packet in avfoundation.packets(container, stream, stopped):
                if stopped():
                    break
                now = time.monotonic()
                came += 1
                if now - minute_at >= MINUTE_LINE_S:
                    rate = came / (now - minute_at)
                    # Said when the rate moved, else every 10 minutes (1,302 same lines; Dew 2026-12-12)
                    if abs(rate - said_rate) > max(1.0, said_rate * 0.1) or now - said_at >= 10 * MINUTE_LINE_S:
                        log.info("%s: the camera's last %.0f s, read by Python: %.1f pictures a second came, %.1f "
                                 "used", self.id, now - minute_at, rate, shown / (now - minute_at))
                        said_rate, said_at = rate, now
                    minute_at, came, shown = now, 0, 0
                if skippable and packet.size:
                    if now - last < gap:
                        continue
                    last = now
                shown += 1
                for frame in packet.decode():
                    self.hdr = hdr_of_trc(frame.color_trc)  # core/hdr_follow.py
                    base = target or (frame.width, frame.height)
                    shrink = self.shrink()
                    if shrink < 1.0:  # shown small everywhere: made that small here, as videos are
                        from sprigcast.sources.media import shrunk

                        self._deliver(*camera_picture(frame, shrunk(base, shrink)), full=base)
                    else:
                        self._deliver(*camera_picture(frame, target))
            else:
                self.status = "camera disconnected, retrying"
        except Exception as exc:  # unplugged mid-stream
            log.info("%s: camera stopped: %s", self.id, exc)
            self.status = "camera disconnected, retrying"
        finally:
            container.close()
        return True

    # OpenCV: the fallback --------------------------------------------------------------

    def _run_opencv(self, device: CameraDevice) -> bool:
        if sys.platform == "darwin":
            # FFmpeg's AVFoundation reads Mac cameras; OpenCV's would ask for the camera a second time. The Mac
            # download carries no OpenCV at all (pyproject.toml), so this is checked before trying to load it.
            return False
        try:
            cv2 = _cv2()
        except RuntimeError as exc:
            self.status = str(exc)
            return False
        cap = cv2.VideoCapture(device.index, cv2.CAP_V4L2 if sys.platform.startswith("linux") else cv2.CAP_DSHOW)
        self.backend = "OpenCV"
        if not cap.isOpened():
            cap.release()
            self.status = "camera busy or not available, retrying"
            return False
        w, h, fps = self._mode()
        # FOURCC must be set before the size for DirectShow to pick the MJPG mode.
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        cap.set(cv2.CAP_PROP_FPS, fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # always the newest frame, no backlog
        got = cap.get(cv2.CAP_PROP_FPS)
        self.status = (f"capturing {int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}"
                       + (f" @ {got:.0f}" if got else ""))
        try:
            while not (self._stop.is_set() or self._restart.is_set()):
                ok, frame = cap.read()
                if not ok or frame is None:
                    self.status = "camera disconnected, retrying"
                    break
                self._deliver(frame)
        finally:
            cap.release()
        return True


# A capture card is dark for its first seconds even with its input on. Lit within these it was only starting: its sizes
# were read moments ago. Opening it again then gave the same size and a blink, 6 to 7 s after every start (the PC's card,
# builds 12 to 14).
CARD_STARTS_S = 10.0


class SignalWatch:
    """Whether a capture card that opened bigger than asked has just been given a signal, from a look at its
    picture every EVERY_S. The PC's HD60 X (2026-11-24) lists only 2560x1440 while it has no signal, so it was
    opened at that; a console then sent 1080p and the card showed "INVALID OUTPUT RESOLUTION SELECTED" (it never
    upscales, and gives what the app asked for). Dark then lit: closed and opened again, its list read afresh.

    Only while the picture has been dark since the card opened: once it has shown a picture the watch ends. On the
    PC (2026-11-24, EDID Internal, PS5 at 1440p) a game's black loading screen read as "a signal came" and the card
    was opened again mid-game, twice in 12 s, each a gap in the picture."""

    EVERY_S = 3.0
    DARK_MEAN = 24.0  # TV-range black is 16
    DARK_SPREAD = 6.0

    def __init__(self) -> None:
        self.dark = False
        self.next = 0.0
        self.ended = False

    def due(self, now: float) -> bool:
        if self.ended or now < self.next:
            return False
        self.next = now + self.EVERY_S
        return True

    def look(self, mean: float, spread: float) -> bool:
        """True when the picture lights up after being dark since the card opened (a signal arrived); a picture
        lit once ends the watch, so a dark scene later on never reopens the card."""
        if self.ended:
            return False
        dark = mean < self.DARK_MEAN and spread < self.DARK_SPREAD
        lit = self.dark and not dark
        self.dark = dark
        if not dark:
            self.ended = True
        return lit


def picture_light(frame) -> tuple[float, float] | None:
    """(mean, spread) of a camera picture's brightness, from a sparse sample: a player's (pixels, order)."""
    if not isinstance(frame, tuple) or len(frame) != 2:
        return None
    pixels, order = frame
    try:
        if str(order).startswith("I420"):
            rows = pixels.shape[0] * 2 // (5 if str(order).startswith("I420A") else 3)
            sample = pixels[:rows:8, ::8]
        else:
            sample = pixels[::8, ::8, :3]
        sample = sample.astype(np.float32)
        return float(sample.mean()), float(sample.std())
    except Exception:  # noqa: BLE001 - a look, never in the way
        return None


def forget_refusals(device: str) -> None:
    """A card given a signal lists other sizes: what it refused before is asked again."""
    for key in [k for k in _not_given if k[0] == device]:
        _not_given.discard(key)


_captures_seen: dict[str, dict] = {}  # device name -> what it was asked for and gave, since SprigCast started


def _note_capture(feed: _Feed, device_name: str) -> None:
    """Remember how a camera or capture card opened, for the reports (capture_lines)."""
    mode = feed.opened_with or {}
    seen = {"asked": feed._mode(), "given": tuple(feed.given or ()), "mode": dict(mode),
            "how": feed.backend or "Python", "offers": feed.modes_seen}
    if _captures_seen.get(device_name) != seen:
        _captures_seen[device_name] = seen


def capture_lines() -> list[str]:
    """A "Capture devices" section for the tester report and the stream report: each camera or capture card opened
    since SprigCast started, the mode asked for, what it gave and what it offers. Which devices testers use, and how
    they open, says which settings and fixes matter (user 2026-11-27). The day's log has the same, until it rolls
    over."""
    lines = ["Capture devices:"]
    for name, seen in sorted(_captures_seen.items()):
        w, h, fps = seen["asked"]
        mode = seen["mode"]
        gave = "x".join(map(str, seen["given"])) if seen["given"] else mode.get("video_size", "")
        fmt = mode.get("pixel_format") or mode.get("vcodec") or ""
        rate = f" at {mode['framerate']} fps" if mode.get("framerate") else ""
        lines.append(f"  {name}: asked {w}x{h} at {fps} fps, gives {' '.join(filter(None, [gave, fmt])) or 'unknown'}"
                     f"{rate}, read by {seen['how']}; offers {modes_line(seen['offers']) or 'no list'}")
    if len(lines) == 1:
        lines.append("  none opened since SprigCast started")
    lines += [f"  the engine said: {said.removeprefix('media: ')}" for said in sprigcore.camera_said]
    return lines


LINUX_ENGINE_GIVE_UP_S = 6.0  # a Linux camera the engine hasn't opened by then goes back to Python's reader


def _mac_refused(name: str) -> str:
    """What a Mac camera that never opened needs, as the Python reader says it (_Feed._open_avfoundation)."""
    from sprigcast.sources import avfoundation

    if avfoundation.is_phone_screen(name):
        return "iPhone not available: plug it in, unlock it and tap Trust This Computer"
    return "camera not available: allow SprigCast in System Settings, Privacy & Security, Camera"


def _engine_choices(feed: _Feed, device: CameraDevice) -> tuple[str, list[tuple[str, dict]]]:
    """The input device and the (name, options) the engine's player tries, best first: the camera's own modes for
    the size and rate asked for, then guesses from strict to loose (as _Feed._open_ffmpeg)."""
    w, h, fps = feed._mode()
    if sys.platform == "darwin":  # AVFoundation, as Python opened it (sources/avfoundation.py), the sound left out
        from sprigcast.sources import avfoundation

        modes = (avfoundation.phone_modes(fps) if avfoundation.is_phone_screen(device.name)
                 else avfoundation.camera_modes(w, h, fps))
        feed.modes_seen, feed.asked_first, feed.raw_listed = [], [], "not listed on a Mac"
        return "avfoundation", [(f"{device.name}:none", mode) for mode in modes]
    if sys.platform.startswith("linux"):  # SprigCast's own V4L2 reader (camera_reader_v4l2.cpp), by device path
        feed.modes_seen, feed.asked_first, feed.raw_listed = [], [], "not listed on Linux"
        size, rate = f"{w}x{h}", str(fps)
        modes = [{"video_size": size, "framerate": rate, "input_format": "mjpeg"},  # most webcams at 720p and up
                 {"video_size": size, "framerate": rate},  # any format at that size and rate
                 {"video_size": size},
                 {"video_size": "1280x720", "framerate": "30"},
                 {}]  # its own mode
        return "v4l2", [(device.path or f"/dev/video{device.index}", mode) for mode in modes]
    names = [f"video=@device_pnp_{device.path}"] if device.path.startswith("\\\\?\\") else []
    names.append(f"video={device.name}")
    listed = []
    for name in names:
        feed.modes_seen = listed_modes(name)
        listed = choose_modes(feed.modes_seen, w, h, fps)
        if feed.modes_seen:
            break
    feed.asked_first = asked_first(feed.modes_seen, w, h, fps, device.name)
    feed.raw_listed = next((_raw_listed[name] for name in names if name in _raw_listed), "not kept")
    custom = custom_modes(feed.settings, feed.modes_seen)
    if custom:
        feed.asked_first = []
    modes = [*custom, *feed.asked_first, *listed,
             {"video_size": f"{w}x{h}", "framerate": str(fps), "vcodec": "mjpeg"},
             {"video_size": f"{w}x{h}", "framerate": str(fps)},
             {"video_size": f"{w}x{h}"},
             *other_modes(feed.modes_seen, w, h, fps, listed),
             {}]
    return "dshow", [(name, mode) for name in names for mode in modes]


_mapped: set[str] = set()  # cameras whose opening the memory map was logged around (_run_engine)
_feeds: dict[tuple, _Feed] = {}  # device + mode -> the feed sources share
_closing: dict[tuple, _Feed] = {}  # feeds told to stop without waiting (a source went to sleep)
_feeds_lock = threading.Lock()


_PER_SOURCE = ("pause_off_screen", "width", "height", "fps", "delay_ms",
               "stand_by", "stand_by_style", "stand_by_line", "stand_by_own")  # Stand By keeps the camera open  # a shared feed takes the biggest mode
# (_Feed.widen) and the longest delay (_Feed.delay)

MAX_DELAY_MS = 1000
LOST_LOOK_AGAIN_S = 10  # a camera gone this long is looked up again (a new device path, new modes)


def _asked_rate(choices: list[tuple[str, dict]], fps: int) -> float:
    """Pictures a second the camera was asked for: the mode tried first may be slower than what was wanted."""
    try:
        return min(float(fps), float(choices[0][1].get("framerate", fps)))
    except (IndexError, ValueError, AttributeError):  # no modes, or one without a rate
        return float(fps)


def delay_of(settings: dict[str, Any]) -> float:
    """A source's Video delay in seconds (settings["delay_ms"], 0 to MAX_DELAY_MS)."""
    try:
        return max(0, min(MAX_DELAY_MS, int(settings.get("delay_ms") or 0))) / 1000
    except (TypeError, ValueError):
        return 0.0


class DelayLine:
    """A camera's pictures held back `seconds` after they came (Python reads the camera; the engine's player
    holds its own). The voice through Wave Link, NVIDIA Broadcast and Voicemod reached the stream about 0.4 s
    after the mouth moved (the PC, 2026-11-25): holding the picture back as long lines them up again. Holds at
    most MAX_HELD pictures; the newest due one is what shows."""

    MAX_HELD = 128
    _now = staticmethod(time.monotonic)

    def __init__(self) -> None:
        self._held: deque = deque()
        self._lock = threading.Lock()

    def put(self, item, now: float | None = None) -> None:
        with self._lock:
            self._held.append((self._now() if now is None else now, item))
            while len(self._held) > self.MAX_HELD:
                self._held.popleft()

    def take(self, seconds: float, now: float | None = None):
        """The newest picture that has waited `seconds`, or None (nothing new is due)."""
        due = (self._now() if now is None else now) - seconds
        found = None
        with self._lock:
            while self._held and self._held[0][0] <= due:
                found = self._held.popleft()[1]
        return found

    def clear(self) -> None:
        with self._lock:
            self._held.clear()


# What the feed itself reads (the device, and a Custom device mode): only these keep two sources of one camera
# apart. Every other key once did: the PC's HD60 X and Facecam were each read twice, once for the horizontal canvas's
# source and once for the vertical's, four readers at ~40% of a core while live (Dew, owner's PC, build 19).
# SPRIGCAST_CAMERA_FEED_ALL_KEYS=1: every setting but _PER_SOURCE keeps them apart, as before.
_FEED_KEYS = ("name", "path", "capture_mode", "capture_size", "capture_fps", "capture_format")


def _feed_key(settings: dict[str, Any]) -> tuple:
    """Sources with the same device share a feed, whatever size and rate each asks for; mirroring is done per
    source (with the engine its player mirrors, so a mirrored source has a feed of its own)."""
    native = sprigcore.use_native_camera()
    if os.environ.get("SPRIGCAST_CAMERA_FEED_ALL_KEYS"):
        skip = _PER_SOURCE if native else ("mirror", *_PER_SOURCE)
        return tuple(sorted((k, repr(v)) for k, v in settings.items() if k not in skip))
    keys = (*_FEED_KEYS, "mirror") if native else _FEED_KEYS
    if settings.get("capture_mode") != "custom":  # its mode's own keys only matter while it's set
        keys = tuple(k for k in keys if not k.startswith("capture_") or k == "capture_mode")
    # The name as Elgato spells it either way (find_camera): one camera, one feed
    return tuple(sorted((k, repr(_plain(str(v)) if k == "name" else v)) for k, v in settings.items()
                        if k in keys and (k != "mirror" or v)))


def _say_why_apart(source_id: str, key: tuple, name: str) -> None:
    """Said once a camera is read a second time (feeds lock held): which setting keeps it apart from the other."""
    mine = dict(key)
    for other_key, feed in _feeds.items():
        theirs = dict(other_key)
        if feed.id == source_id or (theirs.get("name"), theirs.get("path")) != (mine.get("name"), mine.get("path")):
            continue
        apart = sorted(k for k in set(mine) | set(theirs) if mine.get(k) != theirs.get(k))
        log.info("%s: %s is read a second time (also for %s): their %s differ", source_id, name or "the camera",
                 feed.id, ", ".join(apart) or "settings")
        return


def _joinable(key: tuple) -> _Feed | None:
    """The open feed of the same camera that a source with this key can share (feeds lock held): one side reads
    the camera in Auto, the other in a Custom device mode, so both can be one reader in the Custom mode (Dew, owner's
    PC, build 21: the horizontal Facecam and HD60 X Custom, the vertical ones Auto, so still four readers). Two
    Custom modes the camera reads alike are one reader too (_one_custom_mode); different ones stay apart. None: none, or SPRIGCAST_CAMERA_FEED_ALL_KEYS=1."""
    if os.environ.get("SPRIGCAST_CAMERA_FEED_ALL_KEYS") or os.environ.get("SPRIGCAST_CAMERA_AUTO_APART"):
        return None
    mine = dict(key)
    same = {k: v for k, v in mine.items() if not k.startswith("capture_")}
    custom = mine.get("capture_mode") == repr("custom")
    for other_key, feed in _feeds.items():
        if {k: v for k, v in dict(other_key).items() if not k.startswith("capture_")} != same:
            continue
        theirs = dict(_feed_key(feed.settings))  # what the feed reads now (an Auto feed a Custom source joined)
        if not custom or theirs.get("capture_mode") != repr("custom") or _one_custom_mode(mine, theirs):
            return feed
    return None


def _one_custom_mode(mine: dict, theirs: dict) -> bool:
    """Two Custom device modes the camera reads alike: the same size and rate, and the same format or one of them
    Automatic ("": the camera's own pick). The owner's Facecam, build 21: nv12 for the horizontal canvas and
    Automatic for the vertical kept it read twice."""
    if any(mine.get(k) != theirs.get(k) for k in ("capture_size", "capture_fps")):
        return False
    a, b = mine.get("capture_format", repr("")), theirs.get("capture_format", repr(""))
    return a == b or repr("") in (a, b)


@register("camera")
class CameraSource(Source):
    """Settings: name, path, width, height, fps, mirror (bool), pause_off_screen (bool); capture_mode ("auto" or
    "custom") with capture_size [w, h], capture_fps and capture_format ("" for any): the device's own mode."""

    channel_order = "BGR"  # of the picture video_frame() last returned: BGR (OpenCV) or packed YUV planes
    sleeps = True  # only used when "Sources that aren't on screen" is set to pause cameras too

    def __init__(self, source_id: str, settings: dict[str, Any]):
        self._feed: _Feed | None = None  # the last feed this source used, attached or not
        self._attached = False
        self._status = "starting"
        self._wanted = False  # started (and not stopped or asleep): with none picked, picking one opens it
        super().__init__(source_id, settings)
        self._frames: Mailbox[np.ndarray] = Mailbox()
        self._held = DelayLine()  # with a Video delay, while Python reads the camera
        self._size = (int(settings.get("width", 1280)), int(settings.get("height", 720)))
        self.status = "starting"

    # What the camera is doing comes from the shared feed while this source is attached to one.
    @property
    def status(self) -> str:
        return self._feed.status if self._attached and self._feed is not None else self._status

    @status.setter
    def status(self, value: str) -> None:
        self._status = value

    @property
    def backend(self) -> str:
        return self._feed.backend if self._feed is not None else ""

    @property
    def modes_seen(self) -> list:
        return self._feed.modes_seen if self._feed is not None else []

    @property
    def opened_with(self) -> dict | None:
        return self._feed.opened_with if self._feed is not None else None

    @property
    def open_errors(self) -> list[str]:
        return self._feed.open_errors if self._feed is not None else []

    @property
    def shared(self) -> bool:
        """True while another source uses the same open camera."""
        return self._attached and self._feed is not None and len(self._feed.subscribers) > 1

    def start(self) -> None:
        if self._attached:
            return
        self._wanted = True
        if not picked(self.settings):
            # (Dew, build 18, C1) a new Camera showed the room while its panel said "no camera picked": with none
            # picked there's no feed, no device list and nothing opened; picking one starts it (update)
            if self._status != "no camera picked":
                log.info("%s: no camera picked, so none is opened", self.id)
            self.status = "no camera picked"
            return
        key = _feed_key(self.settings)
        with _feeds_lock:
            feed = _feeds.get(key)
            if feed is None:
                feed = _joinable(key)
                if feed is not None:
                    _feeds[key] = feed  # (one feed, two keys: an Auto and a Custom source of one camera)
                    if self.settings.get("capture_mode") == "custom" and (
                            feed.settings.get("capture_mode") != "custom"
                            or (self.settings.get("capture_format") and not feed.settings.get("capture_format"))):
                        log.info("%s: shares %s's reading of the camera, now in its Custom device mode%s",
                                 self.id, feed.id, f" ({self.settings['capture_format']})"
                                 if self.settings.get("capture_format") else "")
                        feed.settings = {**feed.settings, **{k: v for k, v in self.settings.items()
                                                             if k.startswith("capture_")}}
                        feed._restart.set()
            new = feed is None
            if new:
                old = _closing.pop(key, None)
                _say_why_apart(self.id, key, str(self.settings.get("name") or ""))
                feed = _feeds[key] = _Feed(self.id, self.settings)
            feed.subscribers.append(self)
            self._feed, self._attached = feed, True
            if not new:
                feed.widen()
        if new:
            feed.start(after=old)  # old: still closing the device after a sleep(), let it finish first

    def _leave(self, wait: bool) -> None:
        if not self._attached or self._feed is None:
            return
        feed = self._feed
        with _feeds_lock:
            self._attached = False
            if self in feed.subscribers:
                feed.subscribers.remove(self)
            last = not feed.subscribers
            keys = [k for k, f in _feeds.items() if f is feed] if last else []
            for key in keys:  # (an Auto and a Custom source of one camera share a feed under two keys)
                del _feeds[key]
                # Remembered while it closes, waited for or not (a removed camera closes on the closing
                # helper now): the same camera opened again meanwhile waits for it on its own thread.
                _closing[key] = feed
        if last:
            feed.stop(wait)
            if wait and keys:
                with _feeds_lock:
                    for key in keys:
                        if _closing.get(key) is feed:
                            del _closing[key]

    def stop(self) -> None:
        self._wanted = False
        self._leave(wait=True)

    def sleep(self) -> None:
        self._wanted = False
        self._leave(wait=False)  # the camera thread closes the device on its own; don't wait for it here
        self._frames = Mailbox()
        self.status = "paused (not on screen)"

    def wake(self) -> None:
        self.status = "starting"
        self.start()

    def update(self, settings: dict[str, Any]) -> None:
        was, now = self.settings.get("name"), settings.get("name")
        if (was, self.settings.get("path")) != (now, settings.get("path")):
            # Row 213 (build 35): camera-2 went from Camera Hub's virtual camera to the Facecam itself and back with
            # nothing saying why. A pick by hand logs its own line just before this one (main window).
            log.info("%s: camera changed from %r to %r", self.id, was, now)
        reopen = _feed_key(settings) != _feed_key(self.settings)
        new_mode = _mode_of(settings) != _mode_of(self.settings)
        super().update(settings)
        if not self._attached:
            if getattr(self, "_wanted", False) and picked(settings) and self._status == "no camera picked":
                log.info("%s: a camera was picked, so it opens now", self.id)
                self.status = "starting"
                self.start()
            return
        feed = self._feed
        if not reopen:
            if new_mode:
                with _feeds_lock:
                    alone = feed.subscribers == [self]
                    if alone:  # its own camera: the mode asked, smaller too
                        feed.retune(settings)
                    else:
                        feed.widen()
            return
        with _feeds_lock:
            alone = feed.subscribers == [self] and _feed_key(settings) not in _feeds
            if alone:  # keep the thread: it closes the camera and opens the new mode in order
                for key in [k for k, f in _feeds.items() if f is feed]:
                    del _feeds[key]
                _feeds[_feed_key(settings)] = feed
                feed.retune(settings)
        if not alone:
            self._leave(wait=False)
            self.start()

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    def fit(self, picture: tuple[int, int]) -> tuple[int, int]:
        """This source's size for the feed's picture: the picture shrunk to fit the mode this source asks for, as
        if it had the camera to itself (a shared feed may be open at a bigger mode, for another source)."""
        w, h, _ = _mode_of(self.settings)
        return shrunk_size(picture, (w, h)) or picture

    @property
    def engine_player(self) -> sprigcore.MediaPlayer | None:
        """The engine's player reading this camera (with the native engine): render/engine.py hands it over, and
        the render thread then only calls :meth:`engine_tick`."""
        feed = self._feed
        return feed.player if self._attached and feed is not None else None

    @property
    def engine_layout(self) -> tuple[int, int] | None:
        """The size the engine lays this source out at when its feed's player plays another (a feed shared with
        a source asking a bigger mode plays that one's); None: the player's own size."""
        feed = self._feed
        picture = getattr(feed, "picture", None) if self._attached else None
        return self._size if picture and self._size != picture and min(self._size) > 0 else None

    def engine_tick(self) -> None:
        """Render thread, on a tick the engine showed the picture itself: nothing to do (the feed keeps the size)."""

    def video_frame(self) -> np.ndarray | None:
        player = self.engine_player
        if player is not None:  # read back for a picture Python needs itself
            try:
                got = player.video_frame()
            except sprigcore.NativeError:
                return None
            if got is None or isinstance(got, str):
                return None
            frame, self.channel_order = got
            return frame
        seconds = delay_of(self.settings)
        item = self._held.take(seconds) if seconds > 0 else self._frames.take()
        if item is None:
            return None
        frame, self.channel_order = item
        return frame

    shrinks = True  # the renderer says how small it's shown (set_shrink); `size` stays the full picture's
    shrink = 1.0

    def set_shrink(self, shrink: float) -> None:
        """Render thread: shown at most `shrink` of its size; the feed makes its next frames that small (unless
        another source of the same camera is shown bigger)."""
        self.shrink = shrink

    def _receive(self, frame: np.ndarray, order: str = "BGR", size: tuple[int, int] | None = None,
                 full: tuple[int, int] | None = None) -> None:
        """A frame from the feed's capture thread. The array is shared with other sources: read only."""
        size = size or (frame.shape[1], frame.shape[0])
        if self.settings.get("mirror"):
            frame = mirror_picture(frame, order, size)
        self._size = self.fit(full or size)
        if delay_of(self.settings) > 0:  # kept a while: its own copy (the feed may reuse its picture)
            self._held.put((frame.copy(), order))
        else:
            self._held.clear()
            self._frames.put((frame, order))
