"""SprigCast's native engine (native/core, sprigcore.dll), reached from Python.

The engine is moving to C++ one part at a time (docs/native-engine.md): everything that touches frames and sound
runs on the engine's own threads, which never wait on Python's lock (the GIL). Python keeps the screens,
settings, plugins and the Control API and only sends the engine commands.

This module is the only place Python talks to the DLL. ctypes lets go of the GIL for the whole of every call, and
the engine never calls back into Python: its log lines wait in a queue that :func:`drain_log` moves into
SprigCast's own log.

The engine (Sapwood) is the only thing that draws. A missing or older DLL means no picture, and the window says to
install SprigCast again (:func:`missing_message`). ``SPRIGCAST_ENGINE=python`` is for the tests: the engine stays off.
"""

from __future__ import annotations

import ctypes
import functools
import hashlib
import logging
import os
import sys
import time
import threading
import weakref
from pathlib import Path

log = logging.getLogger("sprigcast.native")

INTERFACE_VERSION = 59  # include/sprigcore.h SC_INTERFACE_VERSION this module was written for
PUSH_OFF, PUSH_TALK, PUSH_MUTE = 0, 1, 2  # sc_mixer_push_set modes
DLL_NAME = "sprigcore.dll"

SC_OK = 0
DEVICE_WARP = 1
ERRORS = {-1: "bad argument", -2: "graphics device", -3: "shader", -4: "out of memory", -5: "internal",
          -6: "faulted", -7: "graphics card lost", -8: "timed out"}
FAULTED, DEVICE_LOST, TIMEOUT = -6, -7, -8  # FAULTED, DEVICE_LOST: the device is shut off (crash gate)
UPLOAD_KEEP = 1
# Screen capture in the engine (sc_engine_source_capture): flags, then how a capture is doing.
SCREEN_CURSOR, SCREEN_BORDER, SCREEN_OPAQUE = 1, 2, 4
SCREEN_NONE, SCREEN_STARTING, SCREEN_RUNNING, SCREEN_ENDED, SCREEN_REFUSED = 0, 1, 2, 3, 4
ENGINE_CANVASES = 16  # SC_ENGINE_CANVASES: was 4, and Filters' two views with Build or Instant replay left one out (PC 2026-11-30)
ENGINE_OUTPUTS = 8  # NV12 outputs per canvas (SC_ENGINE_OUTPUTS)
OUTPUT_SHARE = 1  # an output whose frames stay on the card as NV12 textures (SC_OUTPUT_SHARE)
SCALE_MODES = {"bilinear": 0, "area": 1, "bicubic": 2, "lanczos": 3}
FORMATS = {"RGBA": 0, "BGRA": 1, "RGB": 2, "BGR": 3, "BGRX": 4, "pBGRA": 5, "I420": 6, "I420A": 7, "NV12": 8}
MAX_HALOS = 4
_LEVELS = {10: logging.DEBUG, 20: logging.INFO, 30: logging.WARNING, 40: logging.ERROR}
VENDORS = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x1022: "AMD", 0x8086: "Intel", 0x1414: "Microsoft"}


class NativeError(RuntimeError):
    """An engine call failed; the message is the engine's own."""

    def __init__(self, code: int, message: str):
        super().__init__(f"{message or ERRORS.get(code, 'error')} ({code})")
        self.code = code


class AdapterInfo(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_wchar * 128),
        ("vendor_id", ctypes.c_uint32),
        ("device_id", ctypes.c_uint32),
        ("dedicated_video_memory", ctypes.c_uint64),
        ("shared_system_memory", ctypes.c_uint64),
        ("software", ctypes.c_int32),
        ("screens", ctypes.c_int32),  # monitors wired to it (0 for a laptop's render-only card; older DLLs: 0)
    ]

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "vendor": VENDORS.get(self.vendor_id, f"0x{self.vendor_id:04X}"),
            "vendor_id": self.vendor_id,
            "device_id": self.device_id,
            "dedicated_mb": self.dedicated_video_memory >> 20,
            "shared_mb": self.shared_system_memory >> 20,
            "software": bool(self.software),
            "screens": int(self.screens),
        }


class Upload(ctypes.Structure):
    _fields_ = [("format", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int), ("stride", ctypes.c_int),
                ("layout_width", ctypes.c_int), ("layout_height", ctypes.c_int), ("yuv", ctypes.c_float * 3)]


class Halo(ctypes.Structure):
    _fields_ = [("mode", ctypes.c_int), ("color", ctypes.c_float * 3), ("alpha", ctypes.c_float),
                ("radius", ctypes.c_float), ("offset", ctypes.c_float * 2), ("boost", ctypes.c_float)]


SHADER_SLOTS = 27  # include/sprigcore.h SC_SHADER_SLOTS: a shader file's own numbers (core/shader_files.py)


class Effects(ctypes.Structure):
    """core/filters.py VideoEffects as the engine takes it (include/sprigcore.h sc_effects)."""

    _fields_ = [
        ("scroll", ctypes.c_float * 2), ("sharpen", ctypes.c_float), ("key_mode", ctypes.c_int),
        ("key_color", ctypes.c_float * 3), ("similarity", ctypes.c_float), ("smoothness", ctypes.c_float),
        ("spill", ctypes.c_float), ("luma", ctypes.c_float * 3), ("gamma", ctypes.c_float),
        ("contrast", ctypes.c_float), ("brightness", ctypes.c_float), ("saturation", ctypes.c_float),
        ("hue", ctypes.c_float), ("opacity", ctypes.c_float), ("tint", ctypes.c_float * 3),
        ("lut", ctypes.c_uint64), ("lut_amount", ctypes.c_float), ("shape", ctypes.c_int),
        ("roundness", ctypes.c_float), ("stretch", ctypes.c_int), ("feather", ctypes.c_float),
        ("border", ctypes.c_float), ("border_color", ctypes.c_float * 3), ("mask", ctypes.c_uint64),
        ("blur", ctypes.c_float), ("pixelate", ctypes.c_float), ("blackout", ctypes.c_float),
        ("spin_turns", ctypes.c_float), ("spin_seconds", ctypes.c_float), ("spin_run", ctypes.c_int),
        ("halo_count", ctypes.c_int), ("halos", Halo * 4),
        ("bg_mode", ctypes.c_int), ("bg_blur", ctypes.c_float), ("bg_edge", ctypes.c_float),
        ("bg_picture", ctypes.c_uint64), ("bg_edge_size", ctypes.c_float), ("bg_steady", ctypes.c_float),
        ("bg_gamma", ctypes.c_float), ("bg_light", ctypes.c_float), ("bg_room_light", ctypes.c_float),
        ("move_from", ctypes.c_float * 4), ("move_seconds", ctypes.c_float), ("move_run", ctypes.c_int),
        ("move_easing", ctypes.c_int),
        ("shader", ctypes.c_uint64), ("shader_live", ctypes.c_int), ("shader_numbers", ctypes.c_ubyte * (SHADER_SLOTS * 16)),
        ("tilt", ctypes.c_float * 3), ("tilt_depth", ctypes.c_float), ("tilt_spin", ctypes.c_float),
        ("blur_kind", ctypes.c_int), ("blur_angle", ctypes.c_float), ("blur_area", ctypes.c_float * 6),
        ("flash_level", ctypes.c_float), ("flash_in", ctypes.c_float), ("flash_seconds", ctypes.c_float),
        ("flash_out", ctypes.c_float), ("flash_run", ctypes.c_int),
        ("shake_size", ctypes.c_float), ("shake_seconds", ctypes.c_float), ("shake_run", ctypes.c_int),
    ]


class BackgroundStatus(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("gpu_ms", ctypes.c_float), ("masks_per_second", ctypes.c_float)]


BACKGROUND_STATES = ("idle", "running", "no_card", "too_slow")  # include/sprigcore.h SC_BACKGROUND_IDLE ...


class Item(ctypes.Structure):
    _fields_ = [
        ("source", ctypes.c_uint64), ("part", ctypes.c_uint64), ("x", ctypes.c_float), ("y", ctypes.c_float),
        ("scale", ctypes.c_float), ("scale_y", ctypes.c_float), ("rotation", ctypes.c_float), ("align", ctypes.c_int),
        ("crop", ctypes.c_int * 4), ("bounds", ctypes.c_int), ("bounds_size", ctypes.c_float * 2),
        ("bounds_align", ctypes.c_int), ("fade", ctypes.c_float), ("effects", ctypes.c_int),
    ]


CENTER = 4  # core/scene.py ALIGNS.index("center")


def draw_items(items):
    """[(picture source id, x, y, width, height, rotation, (left, top, right, bottom) crop, opacity, picture width,
    picture height), ...] (core/drawn.py Drawn.items, with the art's source id and size) as the engine's items:
    each picture's box at x, y (top left, unturned), turned about its middle. None: (None, -1), the list dropped."""
    if items is None:
        return None, -1
    array = (Item * max(1, len(items)))()
    for i, (source, x, y, w, h, rotation, crop, opacity, pw, ph) in enumerate(items):
        it = array[i]
        it.source = key(source)
        it.x, it.y = float(x), float(y)
        cw, ch = max(1, pw - crop[0] - crop[2]), max(1, ph - crop[1] - crop[3])
        it.scale, it.scale_y = float(w) / cw, float(h) / ch
        it.rotation = float(rotation)
        it.align = CENTER
        it.crop[:] = [int(c) for c in crop]
        it.fade = float(opacity)
        it.effects = -1
    return array, len(items)


FACE_POINTS = 468
FACE_PAINT, FACE_PARTS, FACE_HIDE, FACE_BEAUTY, FACE_WARP = 1, 2, 3, 4, 5


class FaceDraw(ctypes.Structure):
    """include/sprigcore.h sc_face_draw."""

    _fields_ = [("picture", ctypes.c_uint64), ("camera", ctypes.c_uint64), ("scene", ctypes.c_uint64),
                ("kind", ctypes.c_int), ("before", ctypes.c_int), ("opacity", ctypes.c_float),
                ("light", ctypes.c_float), ("skin", ctypes.c_float), ("soft", ctypes.c_float),
                ("tint", ctypes.c_float * 3), ("amount", ctypes.c_float),
                ("points", ctypes.c_float * (FACE_POINTS * 3)), ("seen", ctypes.c_float * (FACE_POINTS * 2)),
                ("from_", ctypes.c_float * (FACE_POINTS * 2))]


def face_draws(faces):
    """[dict, ...] as the engine's faces: kind, before, camera (source id), scene (the live bloom's name, as
    :meth:`Engine.show` takes it), picture (source id, paint only), opacity, light, skin, soft, tint, amount, points
    (468 x 3 floats), seen and from_ (468 x 2 floats; from_: warp only); hidden
    people only 4 points, their camera leaf's corners."""
    import numpy as np

    array = (FaceDraw * max(1, len(faces)))()
    for out, face in zip(array, faces):
        out.kind, out.before = int(face["kind"]), int(face["before"])
        out.picture = key(face["picture"]) if face.get("picture") else 0
        out.camera, out.scene = key(face["camera"]), key(face["scene"])
        for name in ("opacity", "light", "skin", "soft", "amount"):
            setattr(out, name, float(face.get(name, 0.0)))
        out.tint[:] = [float(v) for v in face.get("tint", (0, 0, 0))]
        for name in ("points", "seen", "from_"):
            if face.get(name) is not None:
                flat = np.ascontiguousarray(face[name], np.float32).reshape(-1)
                ctypes.memmove(getattr(out, name), flat.ctypes.data, min(flat.nbytes, ctypes.sizeof(getattr(out, name))))
    return array, len(faces)


class SceneEntry(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint64), ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("first_item", ctypes.c_int), ("item_count", ctypes.c_int)]


TRANSITION_MODES = {"fade": 1, "slide": 2, "swipe": 3, "wipe": 4, "leaf": 5, "bloom": 6}  # the rest stay in Python
DIRECTIONS = {"left": (-1.0, 0.0), "right": (1.0, 0.0), "up": (0.0, -1.0), "down": (0.0, 1.0)}


class TransitionSpec(ctypes.Structure):
    """include/sprigcore.h sc_transition."""

    _fields_ = [("mode", ctypes.c_int), ("seconds", ctypes.c_float), ("direction", ctypes.c_float * 2),
                ("softness", ctypes.c_float), ("easing", ctypes.c_int), ("wipe_map", ctypes.c_uint64),
                ("overlay", ctypes.c_uint64), ("cut_seconds", ctypes.c_float), ("matte", ctypes.c_int),
                ("matte_only", ctypes.c_int), ("reserved2", ctypes.c_int)]


MOVE_EASINGS = ("smooth", "ease_out", "ease_in", "linear", "spring")  # SC_MOVE_*: core/scene.py MOVE_EASINGS
MOVE_UNMATCHED = ("fade", "scale", "slide")


class MovePiece(ctypes.Structure):
    """include/sprigcore.h sc_move_piece: one thing a Move draws (render/move.py Piece)."""

    _fields_ = [("source", ctypes.c_uint64), ("part", ctypes.c_uint64), ("quad", (ctypes.c_float * 4) * 4),
                ("opacity", ctypes.c_float), ("effects", ctypes.c_int), ("paired", ctypes.c_int),
                ("reserved", ctypes.c_int)]


class MoveSpec(ctypes.Structure):
    """include/sprigcore.h sc_move. Keeps the arrays it points into (``keep``) while it lives."""

    _fields_ = [("pieces", ctypes.POINTER(MovePiece)), ("old_count", ctypes.c_int), ("new_count", ctypes.c_int),
                ("effects", ctypes.POINTER(Effects)), ("effects_count", ctypes.c_int), ("easing", ctypes.c_int),
                ("unmatched", ctypes.c_int)]


def move_spec(old, new, pairs: dict[int, int], easing: str, unmatched: str) -> MoveSpec:
    """A Move as the engine takes it. old, new: (source id, part key or None, quad, opacity, Effects or None) for
    each piece of the bloom it leaves and the one it goes to, bottom first; pairs: new index -> old index
    (render/move.py pair)."""
    pieces = (MovePiece * max(1, len(old) + len(new)))()
    effects: list = []
    index: dict[int, int] = {}  # id(Effects) -> its place: one copy for a source in both blooms
    for i, (source, part, quad, opacity, fx) in enumerate([*old, *new]):
        p = pieces[i]
        p.source = key(source)
        p.part = key(part) if part else 0
        for c, corner in enumerate(quad):
            for n in range(4):
                p.quad[c][n] = float(corner[n])
        p.opacity = float(opacity)
        p.effects = -1
        if fx is not None:
            if id(fx) not in index:
                index[id(fx)] = len(effects)
                effects.append(fx)
            p.effects = index[id(fx)]
        p.paired = -1
    for j, i in pairs.items():
        pieces[len(old) + j].paired = int(i)
    fx_array = (Effects * max(1, len(effects)))(*effects)
    spec = MoveSpec(pieces, len(old), len(new), fx_array, len(effects),
                    MOVE_EASINGS.index(easing) if easing in MOVE_EASINGS else 0,
                    MOVE_UNMATCHED.index(unmatched) if unmatched in MOVE_UNMATCHED else 0)
    spec.keep = (pieces, fx_array)
    return spec


def move_frame(spec: MoveSpec, progress: float, width: int, height: int) -> list[tuple]:
    """What the engine draws for a Move at ``progress`` (move.cpp, the same as render/move.py frame): (source key,
    part key, quad, opacity, effects index) for each piece, bottom first. Tests only."""
    room = spec.old_count + 2 * spec.new_count
    out = (MovePiece * max(1, room))()
    count = _need().sc_move_frame(ctypes.byref(spec), float(progress), int(width), int(height), out, room)
    _check(min(count, 0))
    return [(p.source, p.part, [tuple(p.quad[c]) for c in range(4)], p.opacity, p.effects) for p in out[:count]]


STINGER_MODE = 8  # SC_TRANSITION_STINGER
STINGER_MATTES = ("none", "right", "below")  # SC_STINGER_MATTE_*


def transition_spec(transition, wipe_map: str | None = None, overlay: str | None = None) -> TransitionSpec | None:
    """core/scene.py Transition as the engine takes it, or None for a kind it doesn't draw this way (cut, move).
    overlay: a stinger's clip, the source id its player is attached under (None: it just cuts)."""
    if transition.kind == "stinger":
        spec = TransitionSpec()
        spec.mode = STINGER_MODE
        spec.seconds = 1.0  # the clip's length: the caller sets it
        sting = transition.stinger
        spec.overlay = key(overlay) if overlay else 0
        spec.cut_seconds = max(0.0, sting.cut_ms / 1000)
        spec.matte = STINGER_MATTES.index(sting.matte) if sting.matte in STINGER_MATTES else 0
        spec.matte_only = int(bool(sting.matte_only))
        return spec
    mode = TRANSITION_MODES.get(transition.kind)
    if mode is None:
        return None
    spec = TransitionSpec()
    spec.mode = mode
    spec.seconds = max(0.001, transition.duration_ms / 1000)
    spec.direction[:] = DIRECTIONS.get(transition.direction, (-1.0, 0.0))
    spec.softness = max(0.0, min(1.0, float(transition.softness)))
    spec.wipe_map = key(wipe_map) if wipe_map else 0
    spec.easing = eased(transition)
    return spec


def eased(transition) -> int:
    """sc_transition.easing for a Transition: 1 + its easing's place in MOVE_EASINGS, 0 for a straight run."""
    name = getattr(transition, "easing", "linear")
    return MOVE_EASINGS.index(name) + 1 if name in MOVE_EASINGS else 0


class EngineStats(ctypes.Structure):
    _fields_ = [
        ("ticks", ctypes.c_uint64), ("late", ctypes.c_uint64), ("presented", ctypes.c_uint64),
        ("preview_skips", ctypes.c_uint64), ("time", ctypes.c_double), ("render_ms_last", ctypes.c_double),
        ("render_ms_avg", ctypes.c_double), ("render_ms_max", ctypes.c_double), ("running", ctypes.c_int32),
        ("faulted", ctypes.c_int32), ("hung", ctypes.c_int32), ("rebuilds", ctypes.c_int32),
        ("canvases", ctypes.c_int32), ("previews", ctypes.c_int32), ("sources", ctypes.c_int32),
        ("canvas_draws", ctypes.c_int32), ("budget_step", ctypes.c_int32), ("preview_cap_fps", ctypes.c_int32),
    ]

    def as_dict(self) -> dict:
        d = {name: getattr(self, name) for name, _ in self._fields_}
        for flag in ("running", "faulted", "hung"):
            d[flag] = bool(d[flag])
        return d


class Snapshot(ctypes.Structure):
    _fields_ = [("scenes", ctypes.POINTER(SceneEntry)), ("scene_count", ctypes.c_int),
                ("items", ctypes.POINTER(Item)), ("item_count", ctypes.c_int),
                ("effects", ctypes.POINTER(Effects)), ("effects_count", ctypes.c_int)]


@functools.lru_cache(maxsize=4096)  # (the same few hundred ids, asked for some 500 times a second while live)
def key(name: str) -> int:
    """The engine's 64-bit id for one of SprigCast's string ids (never 0)."""
    return int.from_bytes(hashlib.blake2b(name.encode("utf-8"), digest_size=8).digest(), "little") or 1


def dll_path() -> Path:
    """Where the DLL is looked for: SPRIGCAST_CORE_DLL, else sprigcast/engine/ (where the installer puts it)."""
    override = os.environ.get("SPRIGCAST_CORE_DLL")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent / "engine" / DLL_NAME


# Functions only the Direct3D 11 engine has (Windows): libsprigcore's OpenGL engine on macOS and Linux goes without.
_WINDOWS_ONLY = frozenset({
    "sc_d3d_device_luid", "sc_page_target_create", "sc_page_target_handles", "sc_page_target_begin",
    "sc_page_target_end", "sc_page_target_read", "sc_page_target_fill", "sc_page_target_destroy",
})


# Functions only libsprigcore's OpenGL engine has (macOS and Linux).
_UNIX_ONLY = frozenset({"sc_engine_source_shared_frame"})

# Functions an older library may lack: only what they are for is missing then (core/drawn.py FACES).
_MAY_LACK = frozenset({"sc_source_draws_faces", "sc_engine_source_draws_faces", "sc_face_draw_kinds",
                       "sc_mixer_source_filters_latency", "sc_debug_frame", "sc_preview_keep", "sc_engines_left_behind",
                       "sc_capture_pause", "sc_engine_source_behind", "sc_engine_canvas_missed"})


def shader_cache_folder() -> Path | None:
    """Where the engine keeps compiled looks between runs (native/core/src/shader_cache.h, next-level item 12): the
    app's "Shader cache" folder, or None with SPRIGCAST_NO_SHADER_CACHE=1."""
    if os.environ.get("SPRIGCAST_NO_SHADER_CACHE", "") not in ("", "0"):
        return None
    try:
        from PySide6.QtCore import QStandardPaths

        base = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation))
    except Exception:  # noqa: BLE001
        base = Path.home() / ".sprigcast"
    return base / "Shader cache"


def _tell_shader_cache() -> None:
    """Sets SPRIGCAST_SHADER_CACHE for the engine before it loads (one set by hand wins)."""
    if os.environ.get("SPRIGCAST_SHADER_CACHE"):
        return
    folder = shader_cache_folder()
    if folder is not None and str(folder) not in ("", "Shader cache"):
        os.environ["SPRIGCAST_SHADER_CACHE"] = str(folder)


@functools.cache
def _lib():
    """The loaded DLL with its functions typed, or None (not built, or an older interface). macOS and Linux: the
    engine's frame loop in libsprigcore (OpenGL, native/core/src/gl_engine.cpp), only while it is asked for
    (SPRIGCAST_ENGINE=native: off by default there until it is tested on a Mac, docs/native-engine.md step 2c)."""
    unix = sys.platform != "win32"
    if unix and engine_choice() != "native":
        return None
    path = parts_path() if unix else dll_path()
    if not path.is_file():
        log.info("native engine: %s isn't there", path)
        return None
    _tell_shader_cache()
    try:
        lib = ctypes.CDLL(str(path))
    except OSError as e:
        log.warning("native engine: couldn't load %s (%s)", path, e)
        return None
    if unix and not hasattr(lib, "sc_engine_create"):
        log.warning("native engine: %s has no frame loop", path)
        return None
    c_int, c_float, vp = ctypes.c_int, ctypes.c_float, ctypes.c_void_p
    out = ctypes.POINTER(vp)
    sigs = {
        "sc_interface_version": (c_int, []),
        "sc_build_info": (ctypes.c_char_p, []),
        "sc_last_error": (ctypes.c_char_p, []),
        "sc_log_drain": (c_int, [ctypes.c_char_p, c_int]),
        "sc_adapter_count": (c_int, []),
        "sc_adapter_info_get": (c_int, [c_int, ctypes.POINTER(AdapterInfo)]),
        "sc_device_create": (c_int, [c_int, c_int, out]),
        "sc_device_destroy": (None, [vp]),
        "sc_device_info": (c_int, [vp, ctypes.POINTER(AdapterInfo), ctypes.POINTER(c_int)]),
        "sc_canvas_create": (c_int, [vp, c_int, c_int, out]),
        "sc_canvas_destroy": (None, [vp]),
        "sc_canvas_clear": (c_int, [vp, c_float, c_float, c_float, c_float]),
        "sc_canvas_draw_bgra": (c_int, [vp, ctypes.c_char_p, c_int, c_int, c_int,
                                        c_float, c_float, c_float, c_float, c_float]),
        "sc_canvas_read_bgra": (c_int, [vp, vp, c_int]),
        "sc_source_upload": (c_int, [vp, ctypes.c_uint64, vp, ctypes.POINTER(Upload)]),
        "sc_source_forget": (c_int, [vp, ctypes.c_uint64]),
        "sc_source_hold": (c_int, [vp, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_double]),
        "sc_source_draws": (c_int, [vp, ctypes.c_uint64, c_int, c_int, ctypes.POINTER(Item), c_int]),
        "sc_face_draw_kinds": (c_int, []),
        "sc_source_draws_faces": (c_int, [vp, ctypes.c_uint64, c_int, c_int, ctypes.POINTER(Item), c_int,
                                          ctypes.POINTER(FaceDraw), c_int]),
        "sc_look_set": (c_int, [vp, ctypes.c_uint64, vp, c_int]),
        "sc_mask_set": (c_int, [vp, ctypes.c_uint64, vp, c_int, c_int, c_int]),
        "sc_shader_set": (c_int, [vp, ctypes.c_uint64, ctypes.c_char_p, c_int]),
        "sc_background_info": (c_int, [ctypes.POINTER(BackgroundStatus)]),
        "sc_snapshot_set": (c_int, [vp, ctypes.POINTER(Snapshot)]),
        "sc_canvas_render": (c_int, [vp, ctypes.c_uint64, ctypes.c_double]),
        "sc_debug_fault": (c_int, [vp, c_int]),
        "sc_debug_frame": (c_int, [vp, ctypes.POINTER(ctypes.c_uint64), c_int, c_int,
                                   ctypes.POINTER(ctypes.c_uint64)]),
        "sc_canvas_render_transition": (c_int, [vp, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_double,
                                                ctypes.POINTER(TransitionSpec), c_float]),
        "sc_engine_canvas_transition": (c_int, [vp, c_int, ctypes.c_uint64, ctypes.POINTER(TransitionSpec)]),
        "sc_engine_canvas_move": (c_int, [vp, c_int, ctypes.c_uint64, c_float, ctypes.POINTER(MoveSpec)]),
        "sc_canvas_render_move": (c_int, [vp, ctypes.POINTER(MoveSpec), ctypes.c_double, c_float]),
        "sc_move_frame": (c_int, [ctypes.POINTER(MoveSpec), c_float, c_int, c_int, ctypes.POINTER(MovePiece), c_int]),
        "sc_engine_create": (c_int, [c_int, c_int, out]),
        "sc_engine_destroy": (None, [vp]),
        "sc_engines_left_behind": (c_int, []),
        "sc_engine_set_rate": (c_int, [vp, c_int, c_int]),
        "sc_engine_canvas_set": (c_int, [vp, c_int, c_int, c_int]),
        "sc_engine_canvas_show": (c_int, [vp, c_int, ctypes.c_uint64]),
        "sc_engine_source_upload": (c_int, [vp, ctypes.c_uint64, vp, ctypes.POINTER(Upload), c_int]),
        "sc_engine_source_forget": (c_int, [vp, ctypes.c_uint64]),
        "sc_engine_source_rest": (c_int, [vp, ctypes.c_uint64, ctypes.c_double]),
        "sc_engine_source_hold": (c_int, [vp, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64]),
        "sc_engine_source_draws": (c_int, [vp, ctypes.c_uint64, c_int, c_int, ctypes.POINTER(Item), c_int]),
        "sc_engine_source_draws_faces": (c_int, [vp, ctypes.c_uint64, c_int, c_int, ctypes.POINTER(Item), c_int,
                                                 ctypes.POINTER(FaceDraw), c_int]),
        "sc_engine_source_marquee": (c_int, [vp, ctypes.c_uint64, c_int, c_int, ctypes.POINTER(Item),
                                             ctypes.POINTER(c_float), c_int, c_int, c_float, c_float, c_float,
                                             c_float, ctypes.c_double]),
        "sc_engine_source_media": (c_int, [vp, ctypes.c_uint64, vp]),
        "sc_engine_source_media_size": (c_int, [vp, ctypes.c_uint64, c_int, c_int]),
        "sc_engine_source_behind": (c_int, [vp, ctypes.c_uint64, ctypes.c_double]),
        "sc_engine_source_shared": (c_int, [vp, ctypes.c_uint64, ctypes.c_wchar_p]),
        "sc_engine_source_shared_frame": (c_int, [vp, ctypes.c_uint64, c_int, c_int, c_int, c_int, ctypes.c_uint64]),
        "sc_engine_source_shared_hold": (c_int, [vp, ctypes.c_uint64, c_int]),
        "sc_engine_source_visual": (c_int, [vp, ctypes.c_uint64, vp]),
        "sc_engine_source_capture": (c_int, [vp, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64, c_int, c_int]),
        "sc_engine_source_capture_hold": (c_int, [vp, ctypes.c_uint64, c_int]),
        "sc_engine_capture_state": (c_int, [vp, ctypes.c_uint64, ctypes.POINTER(c_int), ctypes.POINTER(c_int),
                                            ctypes.POINTER(c_int), ctypes.POINTER(ctypes.c_uint64)]),
        "sc_engine_capture_read": (c_int, [vp, ctypes.c_uint64, vp, c_int, c_int, c_int, ctypes.POINTER(c_int),
                                           ctypes.POINTER(c_int)]),
        "sc_d3d_device_luid": (c_int, [vp, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_int32)]),
        "sc_page_target_create": (c_int, [ctypes.c_uint32, ctypes.c_int32, vp, c_int, c_int, ctypes.c_wchar_p, out]),
        "sc_page_target_handles": (c_int, [vp, out, out, out]),
        "sc_page_target_begin": (c_int, [vp, c_int]),
        "sc_page_target_end": (c_int, [vp, c_int]),
        "sc_page_target_read": (c_int, [vp, vp, c_int]),
        "sc_page_target_fill": (c_int, [vp, vp]),
        "sc_page_target_destroy": (None, [vp]),
        "sc_engine_look_set": (c_int, [vp, ctypes.c_uint64, vp, c_int]),
        "sc_engine_mask_set": (c_int, [vp, ctypes.c_uint64, vp, c_int, c_int, c_int]),
        "sc_engine_shader_set": (c_int, [vp, ctypes.c_uint64, ctypes.c_char_p, c_int]),
        "sc_engine_snapshot_set": (c_int, [vp, ctypes.POINTER(Snapshot)]),
        "sc_engine_preview_attach": (c_int, [vp, c_int, vp, c_int, ctypes.c_uint32, ctypes.POINTER(c_int)]),
        "sc_engine_preview_detach": (c_int, [vp, c_int]),
        "sc_engine_stats_get": (c_int, [vp, ctypes.POINTER(EngineStats)]),
        "sc_engine_memory_note": (c_int, [vp, ctypes.c_char_p, c_int]),
        "sc_engine_redraws_take": (c_int, [vp, ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(ctypes.c_uint32), c_int,
                                           ctypes.POINTER(c_int)]),
        "sc_engine_costs_take": (c_int, [vp, ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(c_float), c_int,
                                         ctypes.POINTER(c_int)]),
        "sc_engine_canvas_read": (c_int, [vp, c_int, vp, c_int, c_int]),
        "sc_engine_canvas_watch": (c_int, [vp, c_int, c_int, c_int, c_int]),
        "sc_engine_canvas_take": (c_int, [vp, c_int, vp, c_int, c_int, ctypes.POINTER(ctypes.c_uint64),
                                          ctypes.POINTER(c_int), ctypes.POINTER(ctypes.c_double)]),
        "sc_engine_canvas_missed": (c_int, [vp, c_int, ctypes.POINTER(ctypes.c_uint64)]),
        "sc_engine_debug_fault": (c_int, [vp, c_int]),
        "sc_canvas_read_nv12": (c_int, [vp, vp, c_int, c_int, c_int]),
        "sc_speed_test_run": (c_int, [c_int, c_int, ctypes.POINTER(SpeedTest)]),
        "sc_engine_output_set": (c_int, [vp, c_int, c_int, c_int, c_int, c_int, c_int]),
        "sc_engine_device": (c_int, [vp, out, ctypes.POINTER(c_int)]),
        "sc_engine_output_take_texture": (c_int, [vp, c_int, c_int, out, ctypes.POINTER(ctypes.c_uint64),
                                                  ctypes.POINTER(c_int), ctypes.POINTER(ctypes.c_double),
                                                  ctypes.POINTER(c_int), ctypes.POINTER(ctypes.c_uint64)]),
        "sc_engine_output_give_back": (c_int, [vp, c_int, c_int, ctypes.c_uint64, c_int]),
        "sc_com_release": (None, [vp]),
        "sc_engine_output_link": (c_int, [vp, c_int, c_int, ctypes.POINTER(OutputLink)]),
        "sc_engine_output_unlink": (c_int, [vp, c_int, c_int, ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(c_int)]),
        "sc_engine_output_link_camera": (c_int, [vp, c_int, c_int, ctypes.c_wchar_p, c_int, c_int, c_int]),
        "sc_engine_output_camera_frames": (c_int, [vp, c_int, c_int, ctypes.POINTER(ctypes.c_uint64)]),
        "sc_engine_output_take": (c_int, [vp, c_int, c_int, vp, ctypes.c_size_t, ctypes.POINTER(c_int),
                                          ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_uint64)]),
    }
    sigs.update(_media_sigs())
    try:
        for name, (restype, argtypes) in sigs.items():
            if unix and name in _WINDOWS_ONLY and not hasattr(lib, name):
                continue  # Direct3D's own: nothing calls them off Windows
            if not unix and name in _UNIX_ONLY and not hasattr(lib, name):
                continue  # OpenGL's own: nothing calls them on Windows
            if name in _MAY_LACK and not hasattr(lib, name):
                continue
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = restype, argtypes
    except AttributeError as e:
        log.warning("native engine: %s is missing a function (%s)", path, e)
        return None
    version = lib.sc_interface_version()
    if version != INTERFACE_VERSION:
        log.warning("native engine: %s has interface %d, SprigCast needs %d",
                    path, version, INTERFACE_VERSION)
        return None
    log.info("native engine: %s", lib.sc_build_info().decode("utf-8", "replace"))
    return lib


def available() -> bool:
    return _lib() is not None


def engine_choice() -> str:
    """"native", or "python" with SPRIGCAST_ENGINE=python (the tests: nothing draws; app/main.py drops it)."""
    return "python" if os.environ.get("SPRIGCAST_ENGINE", "").strip().lower() == "python" else "native"


def parts_path() -> Path:
    """macOS and Linux: the engine's parts without Direct3D (libsprigcore.dylib / .so, native/core/CMakeLists.txt):
    SPRIGCAST_MEDIA_LIB, else sprigcast/engine/ (where packaging/build_unix.sh puts it)."""
    override = os.environ.get("SPRIGCAST_MEDIA_LIB")
    if override:
        return Path(override)
    name = "libsprigcore.dylib" if sys.platform == "darwin" else "libsprigcore.so"
    return Path(__file__).resolve().parent / "engine" / name


def native_parts() -> bool:
    """Whether the engine's own player, mixer, sound filters and writers do their work (not with the tests'
    SPRIGCAST_ENGINE=python)."""
    return engine_choice() == "native"


def missing_message() -> str:
    """The engine's file isn't there, or is another version's: for the user."""
    return ("SprigCast can't draw: its engine's file is missing or damaged.\n\nInstall SprigCast again to put it back. "
            "Your gardens and settings stay.")


def graphics_message(detail: str) -> str:
    """The engine couldn't start on this computer's graphics: for the user."""
    from sprigcast.core.systems import MACHINE

    card = drawing_card()
    return (f"SprigCast couldn't start its graphics{f' ({card})' if card else ''}.\n\nUpdate the graphics driver from "
            f"your {MACHINE}'s maker, Intel, AMD or NVIDIA, then open SprigCast again. Until then it keeps trying by "
            f"itself.\n\nDetails: {detail}")


_engine_failed = ""  # why the engine isn't drawing during this run (render/native_bridge.py fail)
_engine_trying = False  # ...and whether another start is on its way


def note_engine_failed(why: str, trying: bool = False) -> None:
    global _engine_failed, _engine_trying
    _engine_failed, _engine_trying = str(why) or "it stopped", trying


def engines_left_behind() -> int | None:
    """Stopped engines whose stuck frame hasn't ended yet; each is freed once it does. None: this build can't say."""
    lib = _lib()
    return int(lib.sc_engines_left_behind()) if lib is not None and hasattr(lib, "sc_engines_left_behind") else None


def note_engine_works() -> None:
    global _engine_failed
    _engine_failed = ""


def engine_warning() -> str:
    """What the window says while the engine isn't drawing after it stopped (app/engine_warning.py), or ""."""
    if not _engine_failed:
        return ""
    if _engine_failed == MISSING:  # (Petal, build 16) a restart can't bring a missing file back
        return "The picture stopped: a file is missing. Install SprigCast again"
    return "The picture stopped. SprigCast is starting it again" if _engine_trying else \
        "The picture stopped. Restart SprigCast to bring it back"


MISSING = "the engine's file is missing or damaged"  # note_engine_failed's why when it can't load at all


_software: list[bool] = []  # worked out once: whether Windows has only a software renderer


_cards: list[dict] = []  # what software_only() found


def drawing_card() -> str:
    """The name of the card the engine draws on: OpenGL's on a Mac and Linux, on Windows the one chosen in
    Settings, else Windows' preferred one. "" when it can't be told."""
    try:
        software_only()
    except Exception:  # noqa: BLE001 (a look at the system only)
        return ""
    names = [str(card.get("name", "")) for card in _cards]
    if sys.platform == "win32" and len(names) > 1:
        from sprigcast.core import graphics_card

        picked = graphics_card.chosen()
        if picked in names:
            return picked
    return names[0] if names else ""


def software_only() -> bool:
    """True when every graphics card Windows lists is a software renderer (the Microsoft Basic Render Driver: no
    graphics driver, as on a build machine or a fresh install). The engine draws there on the CPU."""
    if not _software:
        found = adapters() if sys.platform == "win32" else _opengl_card()
        _cards[:] = found
        _software.append(bool(found) and all(_is_software(card) for card in found))
        if _software[0]:
            log.info("native engine: only a software renderer here (%s); it draws on the CPU",
                     ", ".join(card["name"] for card in found))
    return _software[0]


def _opengl_card() -> list[dict]:
    """macOS and Linux: the renderer OpenGL gives the engine ([{"name", "software"}]), or [] when none could be
    made. Asked on a thread of its own, from its own handle on the library: making a context current (and letting
    it go) on a thread knocks off one another may have there, and _lib() isn't decided yet."""
    found: list[dict] = []

    def look() -> None:
        try:
            lib = ctypes.CDLL(str(parts_path()))
            if not hasattr(lib, "sc_device_create"):
                return
            vp = ctypes.c_void_p
            lib.sc_device_create.restype, lib.sc_device_create.argtypes = ctypes.c_int, [
                ctypes.c_int, ctypes.c_int, ctypes.POINTER(vp)]
            lib.sc_device_info.restype, lib.sc_device_info.argtypes = ctypes.c_int, [
                vp, ctypes.POINTER(AdapterInfo), ctypes.POINTER(ctypes.c_int)]
            lib.sc_device_destroy.restype, lib.sc_device_destroy.argtypes = None, [vp]
            dev = vp()
            if lib.sc_device_create(0, 0, ctypes.byref(dev)) != SC_OK or not dev.value:
                return
            try:
                info = AdapterInfo()
                if lib.sc_device_info(dev, ctypes.byref(info), None) == SC_OK:
                    found.append({"name": info.name, "software": bool(info.software)})
            finally:
                lib.sc_device_destroy(dev)
        except (OSError, AttributeError) as e:
            log.info("native engine: OpenGL couldn't be asked about its renderer (%s)", e)

    t = threading.Thread(target=look, name="engine card check", daemon=True)
    t.start()
    t.join(10.0)
    return found


def _is_software(card: dict) -> bool:
    return bool(card.get("software")) or (card.get("vendor_id") == 0x1414 and card.get("device_id") == 0x8C)


def use_native() -> bool:
    """True when the engine is on and loads. Parts check this once at start."""
    return engine_choice() == "native" and available()


def set_windows_ducking(opt_out: bool) -> bool:
    """Ask Windows not to turn other apps down when the engine opens a mic (True), or let it (False). Mics opened
    after this follow it. False when there is no engine to tell."""
    lib = _lib() or _media_lib()
    if lib is None:
        return False
    return lib.sc_audio_windows_ducking(int(bool(opt_out))) == 0


camera_said: list[str] = []  # the engine's newest "the camera gives ..." lines (the format a device really sends)
sources_named_by: object = None  # the garden the engine draws (render/engine.py): names its sources in log lines


def named_sources(message: str) -> str:
    """The engine's "[source N]" (its 64-bit id) as the source's name, in quotes: the late-frame line names the source
    a step was mostly done for (late_steps.h). One the garden doesn't have any more: "a source"."""
    if "[source " not in message:
        return message
    import re

    names = {key(s.id): s.name for s in list(getattr(sources_named_by, "sources", None) or ())}

    def name(found) -> str:
        known = names.get(int(found.group(1)))
        return f'"{known}"' if known else "a source"

    return re.sub(r"\[source (\d+)\]", name, message)


def drain_log() -> int:
    """Moves the engine's queued log lines into SprigCast's log. Returns how many lines moved."""
    lib = _lib() or _media_lib()
    if lib is None:
        return 0
    buf = ctypes.create_string_buffer(16384)
    moved = 0
    while True:
        n = lib.sc_log_drain(buf, len(buf))
        if n <= 0:
            return moved
        for line in buf.raw[:n].decode("utf-8", "replace").splitlines():
            level, _, message = line.partition(" ")
            message = named_sources(message)
            # The whole line as the message, not "engine: %s" with it: the log holds back a message written more
            # than ten times a minute (app/logbook.py Floods), and every engine line was that one message. The
            # PC's camera lines never reached the log after a start with ten engine lines before them (2026-11-21).
            log.log(_LEVELS.get(int(level) if level.isdigit() else 20, logging.INFO), "engine: " + message)
            # For the reports' Capture devices (sources/camera.py capture_lines): what it sends, and its colors.
            if "the camera gives " in message or "the camera's colors" in message:
                camera_said.append(message.strip())
                del camera_said[:-6]
            moved += 1


def background_status() -> dict | None:
    """How the Background filter's person finder is doing (state: BACKGROUND_STATES; gpu_ms: time a mask, the
    graphics card's on Windows and the processor's on Macs and Linux, None before it's measured; per_second: masks
    a second). None without the native engine."""
    lib = _lib() or _gl_lib()
    if lib is None or not hasattr(lib, "sc_background_info"):  # (an engine built before it had one)
        return None
    info = BackgroundStatus()
    if lib.sc_background_info(ctypes.byref(info)) != SC_OK:
        return None
    state = BACKGROUND_STATES[info.state] if 0 <= info.state < len(BACKGROUND_STATES) else "idle"
    return {"state": state, "gpu_ms": info.gpu_ms if info.gpu_ms >= 0 else None,
            "per_second": info.masks_per_second}


def _check(code: int) -> None:
    if code != SC_OK:
        lib = _lib() or _media_lib()
        message = lib.sc_last_error().decode("utf-8", "replace") if lib else ""
        drain_log()
        raise NativeError(code, message)


def _need():
    lib = _lib()
    if lib is None:
        raise NativeError(-5, f"the native engine isn't available ({dll_path()})")
    return lib


def _draw_lib():
    """Device and Canvas: the engine on Windows, its OpenGL compositor on macOS and Linux."""
    lib = _lib() or _gl_lib()
    if lib is None:
        raise NativeError(-5, f"the native engine isn't available ({dll_path()})")
    return lib


class SpeedTest(ctypes.Structure):
    """include/sprigcore.h sc_speed_test (version 55)."""

    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("draw_ms", ctypes.c_double),
                ("blur_ms", ctypes.c_double), ("nv12_ms", ctypes.c_double), ("cpu_rows_ms", ctypes.c_double)]


# The compositor's functions the engine's OpenGL side has on macOS and Linux (native/core/src/gl_compositor.cpp,
# docs/native-engine.md "Mac and Linux", step 2): Device and Canvas work there too. Nothing in the app draws with
# them yet; the checks in tests/test_native_compositor.py do.
_GL_DRAWING = ("sc_adapter_count", "sc_device_create", "sc_device_destroy", "sc_device_info", "sc_canvas_create",
               "sc_canvas_destroy", "sc_canvas_clear", "sc_canvas_draw_bgra", "sc_canvas_read_bgra",
               "sc_source_upload", "sc_source_forget", "sc_source_hold", "sc_source_draws", "sc_look_set",
               "sc_mask_set", "sc_shader_set", "sc_snapshot_set", "sc_canvas_render", "sc_debug_fault", "sc_debug_frame",
               "sc_canvas_render_transition", "sc_canvas_read_nv12", "sc_speed_test_run")


@functools.cache
def _gl_lib():
    """macOS and Linux: libsprigcore with its OpenGL compositor typed (_GL_DRAWING), or None (Windows, not built,
    or an older library without it)."""
    if sys.platform == "win32":
        return None
    lib = _media_lib()
    if lib is None or not hasattr(lib, "sc_device_create"):
        return None
    c_int, c_float, vp = ctypes.c_int, ctypes.c_float, ctypes.c_void_p
    out = ctypes.POINTER(vp)
    sigs = {
        "sc_adapter_count": (c_int, []),
        "sc_device_create": (c_int, [c_int, c_int, out]),
        "sc_device_destroy": (None, [vp]),
        "sc_device_info": (c_int, [vp, ctypes.POINTER(AdapterInfo), ctypes.POINTER(c_int)]),
        "sc_canvas_create": (c_int, [vp, c_int, c_int, out]),
        "sc_canvas_destroy": (None, [vp]),
        "sc_canvas_clear": (c_int, [vp, c_float, c_float, c_float, c_float]),
        "sc_canvas_draw_bgra": (c_int, [vp, ctypes.c_char_p, c_int, c_int, c_int,
                                        c_float, c_float, c_float, c_float, c_float]),
        "sc_canvas_read_bgra": (c_int, [vp, vp, c_int]),
        "sc_source_upload": (c_int, [vp, ctypes.c_uint64, vp, ctypes.POINTER(Upload)]),
        "sc_source_forget": (c_int, [vp, ctypes.c_uint64]),
        "sc_source_hold": (c_int, [vp, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_double]),
        "sc_source_draws": (c_int, [vp, ctypes.c_uint64, c_int, c_int, ctypes.POINTER(Item), c_int]),
        "sc_face_draw_kinds": (c_int, []),
        "sc_source_draws_faces": (c_int, [vp, ctypes.c_uint64, c_int, c_int, ctypes.POINTER(Item), c_int,
                                          ctypes.POINTER(FaceDraw), c_int]),
        "sc_look_set": (c_int, [vp, ctypes.c_uint64, vp, c_int]),
        "sc_mask_set": (c_int, [vp, ctypes.c_uint64, vp, c_int, c_int, c_int]),
        "sc_shader_set": (c_int, [vp, ctypes.c_uint64, ctypes.c_char_p, c_int]),
        "sc_snapshot_set": (c_int, [vp, ctypes.POINTER(Snapshot)]),
        "sc_canvas_render": (c_int, [vp, ctypes.c_uint64, ctypes.c_double]),
        "sc_debug_fault": (c_int, [vp, c_int]),
        "sc_debug_frame": (c_int, [vp, ctypes.POINTER(ctypes.c_uint64), c_int, c_int,
                                   ctypes.POINTER(ctypes.c_uint64)]),
        "sc_canvas_render_transition": (c_int, [vp, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_double,
                                                ctypes.POINTER(TransitionSpec), c_float]),
        "sc_canvas_read_nv12": (c_int, [vp, vp, c_int, c_int, c_int]),
        "sc_speed_test_run": (c_int, [c_int, c_int, ctypes.POINTER(SpeedTest)]),
        "sc_background_info": (c_int, [ctypes.POINTER(BackgroundStatus)]),
    }
    try:
        for name, (restype, argtypes) in sigs.items():
            if name in _MAY_LACK and not hasattr(lib, name):
                continue
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = restype, argtypes
    except AttributeError as e:
        log.warning("engine parts: %s has no OpenGL compositor (%s)", parts_path(), e)
        return None
    return lib


def drawing_available() -> bool:
    """Whether Device and Canvas can be made here: the native engine on Windows, its OpenGL side elsewhere."""
    return _lib() is not None or _gl_lib() is not None


def speed_test(width: int = 1920, height: int = 1080) -> dict | None:
    """How fast this PC draws (next-level engine item 9, sc_speed_test_run), in ms: draw (a typical bloom), blur
    (the same with a blurred camera), nv12 (the canvas made NV12 and read back), cpu_rows (a 1080p NV12 picture
    packed on the CPU). Takes a second or so on a device of its own: never on the window's thread, never while
    live. None when the engine isn't here."""
    lib = _lib() or _gl_lib()
    if lib is None or not hasattr(lib, "sc_speed_test_run"):
        return None
    got = SpeedTest()
    code = lib.sc_speed_test_run(int(width), int(height), ctypes.byref(got))
    drain_log()
    if code != SC_OK:
        log.warning("speed test: %s", lib.sc_last_error().decode("utf-8", "replace") if hasattr(lib, "sc_last_error")
                    else code)
        return None
    return {"width": got.width, "height": got.height, "draw_ms": round(got.draw_ms, 2), "blur_ms": round(got.blur_ms, 2),
            "nv12_ms": round(got.nv12_ms, 2), "cpu_rows_ms": round(got.cpu_rows_ms, 2)}


def adapters() -> list[dict]:
    """Every graphics card Windows lists, Windows' preferred one first."""
    lib = _lib()
    if lib is None:
        return []
    found = []
    for i in range(max(0, lib.sc_adapter_count())):
        info = AdapterInfo()
        if lib.sc_adapter_info_get(i, ctypes.byref(info)) == SC_OK:
            found.append(info.as_dict())
    drain_log()
    return found


HYBRID: tuple[str, str] | None = None  # set at start (app/main.py): a hybrid laptop's two chips, by name


def hybrid_split(cards: list[dict], chosen: str = "") -> tuple[str, str] | None:
    """(the card SprigCast draws on, the chip the screen is on) for a hybrid laptop, else None: a hardware card with
    no screen wired to it while another one has the screens. An engine DLL from before screens were counted says 0
    for every card, so nothing is seen there. chosen: the card picked in Settings (core/graphics_card.py) by name;
    drawing on one that has the screens is no split."""
    hardware = [c for c in cards if not c.get("software")]
    blind = [c for c in hardware if not c.get("screens")]
    shown = [c for c in hardware if c.get("screens")]
    picked = next((c for c in hardware if chosen and c["name"] == chosen), None)
    if picked is not None:
        blind = [picked] if not picked.get("screens") else []
    if not blind or not shown:
        return None
    return blind[0]["name"], shown[0]["name"]


# Colour matrices for planar YUV sources: Kr, Kb.
YUV_MATRICES = {"601": (0.299, 0.114), "709": (0.2126, 0.0722), "2020": (0.2627, 0.0593)}


def planar_layout(channel_order: str) -> tuple[int, tuple[float, float, float]] | None:
    """For a planar source ("I420/709/tv", "I420A/601/pc"): (mode, (Kr, Kb, full)); else None.

    Made by sources.media.pack_i420."""
    if not channel_order.startswith("I420"):
        return None
    kind, _, rest = channel_order.partition("/")
    matrix, _, rng = rest.partition("/")
    kr, kb = YUV_MATRICES.get(matrix, YUV_MATRICES["601"])
    return (2 if kind == "I420A" else 1), (kr, kb, 1.0 if rng == "pc" else 0.0)


def _upload_args(frame, channel_order: str, size):
    """A picture as the engine takes it: contiguous bytes and their description."""
    import numpy as np

    kind, _, _rest = channel_order.partition("/")
    fmt = FORMATS.get(kind)
    if fmt is None:
        raise NativeError(-1, f"unknown channel order {channel_order!r}")
    pixels = np.ascontiguousarray(frame, dtype=np.uint8)
    how = Upload()
    how.format = fmt
    how.height, how.width = pixels.shape[:2]
    how.stride = pixels.strides[0]
    if size and size[0] > 0 and size[1] > 0:
        how.layout_width, how.layout_height = int(size[0]), int(size[1])
    if kind.startswith("I420") or kind == "NV12":  # NV12: Y rows, then UVUV rows (the engine repacks it)
        how.yuv[:] = planar_layout("I420/" + _rest if kind == "NV12" else channel_order)[1]
    return pixels, how


class CaptureTarget:
    """A window (an HWND) or a display (an HMONITOR) for the engine to capture (Engine.attach_capture), made by
    sources/capture.py. Two are equal when they ask for the same capture: a new ``serial`` starts it over (a window
    that closed, found again). The render thread links it to the engine, so the source can ask how it is doing and
    read its picture for the pictures Python needs itself."""

    holds = True  # a freeze keeps it running, held (render/engine.py), so it needn't start again afterwards

    def __init__(self, window: int = 0, monitor: int = 0, flags: int = 0, interval_ms: int = 0, serial: int = 0):
        self.window, self.monitor = int(window or 0), int(monitor or 0)
        self.flags, self.interval_ms, self.serial = int(flags), max(0, min(10000, int(interval_ms))), int(serial)
        self._link: tuple[Engine, str] | None = None

    def _values(self) -> tuple[int, int, int, int, int]:
        return self.window, self.monitor, self.flags, self.interval_ms, self.serial

    def __eq__(self, other) -> bool:
        return isinstance(other, CaptureTarget) and self._values() == other._values()

    def __hash__(self) -> int:
        return hash(self._values())

    def __repr__(self) -> str:
        what = f"window {self.window:#x}" if self.window else f"display {self.monitor:#x}"
        return f"CaptureTarget({what}, flags {self.flags}, every {self.interval_ms} ms, #{self.serial})"

    def link(self, engine: Engine | None, source_id: str = "") -> None:
        self._link = (engine, source_id) if engine is not None else None

    @property
    def linked(self) -> bool:
        return self._link is not None

    def state(self) -> tuple[int, int, int, int]:
        """(SCREEN_*, width, height, pictures shown); SCREEN_NONE while no engine has it."""
        link = self._link
        if link is None:
            return SCREEN_NONE, 0, 0, 0
        try:
            return link[0].capture_state(link[1])
        except NativeError:
            return SCREEN_NONE, 0, 0, 0

    def read(self):
        """The newest picture as BGRA rows, or None (no engine, or no picture yet)."""
        link = self._link
        if link is None:
            return None
        try:
            return link[0].capture_read(link[1])
        except NativeError:
            return None


class Device:
    """A Direct3D 11 device. ``warp=True`` is Windows' software renderer (tests)."""

    def __init__(self, adapter: int = -1, warp: bool = False):
        lib = _draw_lib()
        handle = ctypes.c_void_p()
        _check(lib.sc_device_create(adapter, DEVICE_WARP if warp else 0, ctypes.byref(handle)))
        self._handle = handle
        self._canvases: weakref.WeakSet[Canvas] = weakref.WeakSet()
        drain_log()

    @property
    def handle(self) -> ctypes.c_void_p:
        if not self._handle:
            raise NativeError(-1, "the device is closed")
        return self._handle

    def info(self) -> dict:
        info, level = AdapterInfo(), ctypes.c_int()
        _check(_draw_lib().sc_device_info(self.handle, ctypes.byref(info), ctypes.byref(level)))
        d = info.as_dict()
        d["feature_level"] = f"{level.value >> 12}.{(level.value >> 8) & 0xF}"
        return d

    def upload(self, source_id: str, frame, channel_order: str = "RGBA", size: tuple[int, int] | None = None) -> None:
        """A source's new picture, (a NumPy array H x W x C, or
        H x W for planar video). The copy to the card happens in the engine, without Python's lock."""
        pixels, how = _upload_args(frame, channel_order, size)
        _check(_draw_lib().sc_source_upload(self.handle, key(source_id), pixels.ctypes.data, ctypes.byref(how)))

    def forget(self, source_id: str) -> None:
        _check(_draw_lib().sc_source_forget(self.handle, key(source_id)))

    def hold(self, held_id: str, source: str | None = None, scene: str | None = None, time: float = 0.0) -> bool:
        """Source ``held_id`` becomes a still copy of ``source``'s picture as it is now, or of the snapshot scene
        ``scene`` (a sprig) drawn at ``time``: what one item frozen on its own is drawn from. False while there
        is nothing to copy yet. :meth:`forget` lets it go."""
        code = _draw_lib().sc_source_hold(self.handle, key(held_id), key(source) if source else 0,
                                      key(scene) if scene else 0, float(time))
        if code == 1:
            return False
        _check(code)
        return True

    def draws(self, source_id: str, width: int, height: int, items, faces=()) -> None:
        """Source ``source_id`` drawn from a list of pictures (:func:`draw_items`); None drops the list. ``faces``:
        what is drawn on faces among them (:func:`face_draws`)."""
        array, count = draw_items(items)
        if faces:
            drawn, n = face_draws(faces)
            _check(_draw_lib().sc_source_draws_faces(self.handle, key(source_id), int(width), int(height), array, count,
                                                     drawn, n))
            return
        _check(_draw_lib().sc_source_draws(self.handle, key(source_id), int(width), int(height), array, count))

    def set_look(self, name: str, table) -> None:
        """A colour look: n x n x n x 3 floats, red fastest (core/looks.py)."""
        import numpy as np

        data = np.ascontiguousarray(table, dtype=np.float32)
        _check(_draw_lib().sc_look_set(self.handle, key(name), data.ctypes.data, data.shape[0]))

    def set_mask(self, name: str, rgba, luma: bool) -> None:
        import numpy as np

        data = np.ascontiguousarray(rgba, dtype=np.uint8)
        _check(_draw_lib().sc_mask_set(self.handle, key(name), data.ctypes.data, data.shape[1], data.shape[0], int(luma)))

    def set_shader(self, name: str, hlsl: str | None) -> None:
        """An item's own shader (core/shader_files.py hlsl()); None forgets it. NativeError with the compiler's
        first complaint when the graphics card's compiler won't take it."""
        text = (hlsl or "").encode("utf-8")
        _check(_draw_lib().sc_shader_set(self.handle, key(name), text or None, len(text)))

    def set_snapshot(self, snapshot: Snapshot) -> None:
        """What to draw from now on (render/native_snapshot.py builds it). The engine keeps its own copy."""
        _check(_draw_lib().sc_snapshot_set(self.handle, ctypes.byref(snapshot)))

    def frame(self, changed=(), everything: bool = False) -> int:
        """The next frame begins, as the engine counts them (tests only): ``changed`` sources got a new picture since
        the last one, or ``everything`` did (a new snapshot). How many canvas drawings were cut to where something
        changed so far."""
        ids = (ctypes.c_uint64 * max(1, len(changed)))(*[key(s) for s in changed])
        cut = ctypes.c_uint64()
        _check(_draw_lib().sc_debug_frame(self.handle, ids, len(changed), int(everything), ctypes.byref(cut)))
        return cut.value

    def close(self) -> None:
        """Closes the device and every canvas still open on it (a canvas must never outlive its device)."""
        if self._handle:
            for canvas in list(self._canvases):
                canvas.close()
            _draw_lib().sc_device_destroy(self._handle)
            self._handle = ctypes.c_void_p()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class Canvas:
    """A BGRA picture on the graphics card that pictures are drawn onto (the compositor's first step)."""

    def __init__(self, device: Device, width: int, height: int):
        lib = _draw_lib()
        handle = ctypes.c_void_p()
        _check(lib.sc_canvas_create(device.handle, width, height, ctypes.byref(handle)))
        self._handle, self.device, self.width, self.height = handle, device, width, height
        device._canvases.add(self)

    @property
    def handle(self) -> ctypes.c_void_p:
        if not self._handle:
            raise NativeError(-1, "the canvas is closed")
        return self._handle

    def clear(self, r: float, g: float, b: float, a: float = 1.0) -> None:
        _check(_draw_lib().sc_canvas_clear(self.handle, r, g, b, a))

    def draw_bgra(self, pixels: bytes, width: int, height: int, x: float, y: float, w: float, h: float,
                  opacity: float = 1.0, stride: int | None = None) -> None:
        """Draws a straight-alpha BGRA picture into x, y, w, h (bilinear scaling, "over" blending)."""
        stride = stride or width * 4
        if len(pixels) < stride * (height - 1) + width * 4:
            raise NativeError(-1, "the picture is smaller than its size says")
        _check(_draw_lib().sc_canvas_draw_bgra(self.handle, bytes(pixels), width, height, stride, x, y, w, h, opacity))

    def render(self, scene: str, time: float = 0.0) -> None:
        """Draws the snapshot's scene (by its key name) onto this canvas, sprigs first."""
        _check(_draw_lib().sc_canvas_render(self.handle, key(scene), float(time)))

    def render_transition(self, previous: str, scene: str, spec: TransitionSpec, progress: float,
                          time: float = 0.0) -> None:
        """Draws the change from `previous` to `scene` at `progress` (0 .. 1)."""
        _check(_draw_lib().sc_canvas_render_transition(self.handle, key(previous), key(scene), float(time),
                                                   ctypes.byref(spec), float(progress)))

    def read_nv12(self, width: int, height: int, scale: str = "bilinear") -> bytes:
        """The canvas scaled to width x height (even) as NV12.
        Waits for the card: tests only."""
        out = ctypes.create_string_buffer(width * height * 3 // 2)
        _check(_draw_lib().sc_canvas_read_nv12(self.handle, out, int(width), int(height), SCALE_MODES.get(scale, 0)))
        return out.raw

    def read_bgra(self) -> bytes:
        """The canvas as BGRA bytes, top row first. For tests and screenshots, never the frame path."""
        out = ctypes.create_string_buffer(self.width * self.height * 4)
        _check(_draw_lib().sc_canvas_read_bgra(self.handle, out, self.width * 4))
        return out.raw

    def close(self) -> None:
        if self._handle:
            _draw_lib().sc_canvas_destroy(self._handle)
            self._handle = ctypes.c_void_p()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def device_luid(device: int) -> tuple[int, int]:
    """The LUID (low, high) of the graphics card a Direct3D 11 device pointer is on."""
    low, high = ctypes.c_uint32(), ctypes.c_int32()
    _check(_need().sc_d3d_device_luid(device, ctypes.byref(low), ctypes.byref(high)))
    return low.value, high.value


def engine_luid(engine: "Engine") -> tuple[int, int] | None:
    """The card the engine draws on, for the browser helper to draw pages on the same one; None while it has no
    device (rebuilding)."""
    device, _ = engine.device()
    if not device:
        return None
    try:
        return device_luid(device)
    finally:
        com_release(device)


class PageTarget:
    """A browser page's texture on the card (include/sprigcore.h sc_page_target), made by the browser helper on
    the engine's card and shared by ``name``: Qt Quick draws the page into it between :meth:`begin` and
    :meth:`end`, and the engine copies it into the page's source."""

    def __init__(self, luid: tuple[int, int], width: int, height: int, name: str, device: int | None = None):
        """``device``: an earlier target's :attr:`device`, so a resized page keeps drawing with the same one."""
        lib = _need()
        handle = ctypes.c_void_p()
        _check(lib.sc_page_target_create(luid[0], luid[1], device, int(width), int(height), name,
                                         ctypes.byref(handle)))
        self._handle, self.name, self.size = handle, name, (int(width), int(height))
        device, context, texture = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        _check(lib.sc_page_target_handles(handle, ctypes.byref(device), ctypes.byref(context), ctypes.byref(texture)))
        self.device, self.context, self.texture = device.value, context.value, texture.value

    def begin(self, timeout_ms: int = 0) -> bool:
        """True when drawing may start (the engine took the last picture); False: not yet."""
        code = _need().sc_page_target_begin(self._handle, int(timeout_ms))
        if code < 0:
            _check(code)
        return code == 1

    def read(self):
        """Between begin and end: the picture drawn, as straight-alpha RGBA (h, w, 4) uint8."""
        import numpy as np

        w, h = self.size
        rgba = np.empty((h, w, 4), np.uint8)
        _check(_need().sc_page_target_read(self._handle, rgba.ctypes.data, w * 4))
        return rgba

    def fill(self, rgba: tuple[float, float, float, float]) -> None:
        """Between begin and end: the whole texture one colour (premultiplied, 0..1)."""
        colour = (ctypes.c_float * 4)(*rgba)
        _check(_need().sc_page_target_fill(self._handle, colour))

    def end(self, publish: bool = True) -> None:
        """The picture is drawn. ``publish``: the engine may take it; else it was only drawn to be read back."""
        _check(_need().sc_page_target_end(self._handle, int(bool(publish))))

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle:
            _need().sc_page_target_destroy(handle)


def com_release(pointer: int) -> None:
    """IUnknown::Release on a device or texture pointer the engine gave."""
    lib = _lib()
    if pointer and lib is not None:
        lib.sc_com_release(pointer)


def encoder_device(engine_device: int) -> int:
    """A second Direct3D 11 device on the engine's graphics card (sc_encoder_device), a reference of the caller's
    (com_release). 0 when this engine is too old to make one; raises when the card wouldn't."""
    fn = getattr(_lib(), "sc_encoder_device", None)  # added after interface 59
    if fn is None:
        return 0
    if not getattr(fn, "_sc_typed", False):
        fn.restype, fn.argtypes, fn._sc_typed = ctypes.c_int, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)], True
    made = ctypes.c_void_p()
    _check(fn(engine_device, ctypes.byref(made)))
    return made.value or 0


SPARE_FRAMES = 12  # of each size, kept to take output frames into again


_spares: dict[int, list[bytearray]] = {}


def _spare_buffer(size: int) -> bytearray:
    """A buffer of ``size`` bytes for an output frame: one taken before that nobody holds any more, else a new one.

    A new bytearray a frame (3 MB at 1080p) was fresh memory from Windows each time, zeroed page by page: the PC
    took ~420,000 page faults a second live with cameras (2026-11-21), kernel time 30-38%. Whoever takes a frame
    keeps the bytearray (or a view of it, which holds it) while it needs it, so one held by the pool alone is free.
    Called on the render thread only."""
    pool = _spares.setdefault(size, [])
    for buf in pool:
        # held by the pool's list, `buf` and getrefcount's own argument only: nothing else has it
        if sys.getrefcount(buf) <= 3:
            return buf
    buf = bytearray(size)
    if len(pool) < SPARE_FRAMES:
        pool.append(buf)
    return buf


class Engine:
    """The engine's own frame loop (phase 2): a frame thread in the DLL draws every canvas at the frame rate and
    shows them in preview windows. Every call only hands work over and returns at once; the frame thread takes it
    at the start of its next frame. A fault or a lost graphics card is rebuilt from the engine's own copies; when
    :meth:`stats` says ``faulted`` the engine has given up (another one is started: render/native_again.py)."""

    def __init__(self, adapter: int = -1, warp: bool = False, fps: tuple[int, int] = (60, 1)):
        lib = _need()
        handle = ctypes.c_void_p()
        _check(lib.sc_engine_create(adapter, DEVICE_WARP if warp else 0, ctypes.byref(handle)))
        self._handle = handle
        self._sizes: dict[int, tuple[int, int]] = {}
        self._previews: set[int] = set()
        self._seen: dict[int, ctypes.c_uint64] = {}
        self._take_buffers: dict[int, ctypes.Array] = {}  # take()'s, one per canvas
        drain_log()
        self.set_rate(*fps)

    @property
    def handle(self) -> ctypes.c_void_p:
        if not self._handle:
            raise NativeError(-1, "the engine is closed")
        return self._handle

    def set_rate(self, num: int, den: int = 1) -> None:
        _check(_need().sc_engine_set_rate(self.handle, int(num), int(den)))

    def set_canvas(self, index: int, width: int, height: int) -> None:
        """Canvas slot ``index`` at width x height; 0 x 0 removes it."""
        _check(_need().sc_engine_canvas_set(self.handle, index, int(width), int(height)))
        if width and height:
            self._sizes[index] = (int(width), int(height))
        else:
            self._sizes.pop(index, None)

    def show(self, index: int, scene: str | None) -> None:
        """Which snapshot scene canvas ``index`` draws (None: nothing)."""
        _check(_need().sc_engine_canvas_show(self.handle, index, key(scene) if scene else 0))

    def upload(self, source_id: str, frame, channel_order: str = "RGBA", size: tuple[int, int] | None = None,
               keep: bool = False) -> None:
        """As :meth:`Device.upload`. ``keep`` for pictures that don't change: the engine keeps a copy so they
        come back by themselves after a rebuild (video sends its next frame anyway)."""
        pixels, how = _upload_args(frame, channel_order, size)
        _check(_need().sc_engine_source_upload(self.handle, key(source_id), pixels.ctypes.data, ctypes.byref(how),
                                               UPLOAD_KEEP if keep else 0))

    def forget(self, source_id: str) -> None:
        _check(_need().sc_engine_source_forget(self.handle, key(source_id)))

    def rest(self, source_id: str, after_s: float) -> None:
        """Nothing shows this source, and it comes back with the picture it had: the engine's spare copies of its
        pictures go now, and after ``after_s`` seconds its picture leaves the card, kept packed."""
        _check(_need().sc_engine_source_rest(self.handle, key(source_id), max(0.0, float(after_s))))

    def shown_again(self, source_id: str) -> None:
        """A source that rested (:meth:`rest`) is shown again: its picture is back from the next frame on."""
        _check(_need().sc_engine_source_rest(self.handle, key(source_id), -1.0))

    def shown_at(self, source_id: str) -> float | None:
        """When the picture of it the next frame shows came in (time.monotonic()), while it's shown behind; else None."""
        call, clock = getattr(_need(), "sc_faces_shown", None), getattr(_need(), "sc_faces_clock", None)
        if call is None or clock is None:
            return None
        call.restype, call.argtypes = ctypes.c_int, [ctypes.c_uint64, ctypes.POINTER(ctypes.c_double)]
        clock.restype = ctypes.c_double
        at = ctypes.c_double()
        if call(key(source_id), ctypes.byref(at)) <= 0:
            return None
        return round(time.monotonic() - clock() + at.value, 4)

    def hold(self, held_id: str, source: str | None = None, scene: str | None = None) -> None:
        """As :meth:`Device.hold`, made by the frame thread on its next frame that has a picture to copy (and
        again after a rebuild). :meth:`forget` lets it go."""
        _check(_need().sc_engine_source_hold(self.handle, key(held_id), key(source) if source else 0,
                                             key(scene) if scene else 0))

    def draws_faces(self) -> bool:
        """Whether this engine draws on faces, FACE_WARP included (an older library doesn't, and reads FaceDraw
        otherwise)."""
        kinds = getattr(_need(), "sc_face_draw_kinds", None)
        return kinds is not None and kinds() >= FACE_WARP

    def draws(self, source_id: str, width: int, height: int, items, faces=()) -> None:
        """As :meth:`Device.draws`, drawn from the next frame on (and again after a rebuild)."""
        array, count = draw_items(items)
        if faces:
            drawn, n = face_draws(faces)
            _check(_need().sc_engine_source_draws_faces(self.handle, key(source_id), int(width), int(height), array,
                                                        count, drawn, n))
            return
        _check(_need().sc_engine_source_draws(self.handle, key(source_id), int(width), int(height), array, count))

    def source_marquee(self, source_id: str, width: int, height: int, items, moving_from: int, px_per_s: float,
                       clip_x0: float, clip_x1: float, period: float, t0: float) -> None:
        """As :meth:`draws`, with items[moving_from:] sliding left on their own at px_per_s from t0
        (time.perf_counter() seconds), repeating every ``period`` pixels (0: once) and shown only inside
        [clip_x0, clip_x1) (cropped at its edges). items[:moving_from] stay still. The engine draws the slide
        itself; send it again only when the words, look or size change. None drops it."""
        array, count = draw_items(items)
        widths = (ctypes.c_float * max(1, count))(*[float(item[3]) for item in (items or ())])
        _check(_need().sc_engine_source_marquee(self.handle, key(source_id), int(width), int(height), array, widths,
                                                count, int(moving_from), float(px_per_s), float(clip_x0),
                                                float(clip_x1), float(period), float(t0)))

    def attach_media(self, source_id: str, player: "MediaPlayer | None") -> None:
        """Source ``source_id`` shows what ``player`` plays: the frame thread takes each picture from the player
        itself, so a video's pictures never pass through Python. None goes back to :meth:`upload` (the source
        keeps the picture it has)."""
        lib = _need()
        if player is None:
            _check(lib.sc_engine_source_media(self.handle, key(source_id), None))
        elif isinstance(player, SoundVisual):  # an audio visualizer: the engine takes its drawings the same way
            try:
                _check(player._call(lambda visual: lib.sc_engine_source_visual(self.handle, key(source_id), visual)))
            except NativeError:
                if not player.closed:
                    raise
                _check(lib.sc_engine_source_media(self.handle, key(source_id), None))  # closed with its mixer
        else:
            _check(player._call(lambda media: lib.sc_engine_source_media(self.handle, key(source_id), media)))

    def media_size(self, source_id: str, size: tuple[int, int] | None) -> None:
        """A source shown from a player is laid out at ``size`` whatever size the player's pictures are (None: the
        player's own). One camera opened once for sources asking different modes plays the biggest."""
        w, h = size or (0, 0)
        _check(_need().sc_engine_source_media_size(self.handle, key(source_id), int(w), int(h)))

    def behind(self, source_id: str, seconds: float) -> bool:
        """A player's source shows each picture ``seconds`` after it came in, for 1.5 s after each ask, while the face
        finder looks at the newest one (native/core/src/face_behind.h): what is drawn on a face sits on the picture the
        face was found in. 0: as they come again. False when this engine can't."""
        lib = _need()
        if not hasattr(lib, "sc_engine_source_behind"):
            return False
        _check(lib.sc_engine_source_behind(self.handle, key(source_id), float(seconds)))
        return True

    def attach_shared(self, source_id: str, name: str | None) -> None:
        """Source ``source_id`` shows the pictures in the shared memory block ``name`` (a browser page's, written
        by app/browser_helper.py FrameSlot): the frame thread copies each new one onto the card itself. None goes
        back to :meth:`upload` (the source keeps the picture it has)."""
        _check(_need().sc_engine_source_shared(self.handle, key(source_id), name or None))

    def shared_frame(self, source_id: str, slot: int, width: int, height: int, stride: int, slot_bytes: int) -> None:
        """An "fd:" block (a Mac screen helper's file, sources/mac_screen.py): its newest BGRA picture is in ``slot``
        at that size and row length. Any thread: the frame thread copies it onto the card from the file itself."""
        _check(_need().sc_engine_source_shared_frame(self.handle, key(source_id), int(slot), int(width), int(height),
                                                     int(stride), int(slot_bytes)))

    def hold_shared(self, source_id: str, held: bool) -> None:
        """Hold a shared source's picture still (a freeze) while the engine keeps taking the page's pictures, so the
        page never waits for it; False shows them again."""
        _check(_need().sc_engine_source_shared_hold(self.handle, key(source_id), int(bool(held))))

    def attach_capture(self, source_id: str, target: CaptureTarget | None) -> None:
        """Source ``source_id`` shows a window or display captured on the engine's own device (Windows Graphics
        Capture): the frame thread copies each new picture on the card. None stops the capture (the source keeps
        the picture it has)."""
        if target is None:
            _check(_need().sc_engine_source_capture(self.handle, key(source_id), 0, 0, 0, 0))
        else:
            _check(_need().sc_engine_source_capture(self.handle, key(source_id), int(target.window),
                                                    int(target.monitor), int(target.flags), int(target.interval_ms)))

    def hold_capture(self, source_id: str, held: bool) -> None:
        """Hold a capture's picture still (a freeze) while the engine keeps taking Windows' pictures."""
        _check(_need().sc_engine_source_capture_hold(self.handle, key(source_id), int(bool(held))))

    def capture_state(self, source_id: str) -> tuple[int, int, int, int]:
        """(state SCREEN_*, width, height, pictures shown) of a source's capture."""
        state, width, height, frames = ctypes.c_int(), ctypes.c_int(), ctypes.c_int(), ctypes.c_uint64()
        _check(_need().sc_engine_capture_state(self.handle, key(source_id), ctypes.byref(state), ctypes.byref(width),
                                               ctypes.byref(height), ctypes.byref(frames)))
        return state.value, width.value, height.value, frames.value

    def capture_read(self, source_id: str, into=None):
        """A source's captured picture as an (h, w, 4) BGRA array (``into`` reused when it is that size), or None
        when there is none yet: for a picture Python needs itself."""
        import numpy as np

        lib = _need()
        width, height = ctypes.c_int(), ctypes.c_int()
        if into is not None and into.ndim == 3 and into.shape[2] == 4 and into.flags.c_contiguous:
            code = lib.sc_engine_capture_read(self.handle, key(source_id), into.ctypes.data, into.shape[1] * 4,
                                              into.shape[1], into.shape[0], ctypes.byref(width), ctypes.byref(height))
            if code == SC_OK:
                return into if (height.value, width.value) == into.shape[:2] else into[:height.value, :width.value]
        else:
            code = lib.sc_engine_capture_read(self.handle, key(source_id), None, 0, 0, 0, ctypes.byref(width),
                                              ctypes.byref(height))
        if code not in (SC_OK, -1):
            _check(code)
        if width.value < 1 or height.value < 1:
            return None
        frame = np.empty((height.value, width.value, 4), dtype=np.uint8)
        code = lib.sc_engine_capture_read(self.handle, key(source_id), frame.ctypes.data, width.value * 4,
                                          width.value, height.value, ctypes.byref(width), ctypes.byref(height))
        if code == -1:
            return None  # it changed size in between: the next frame reads it
        _check(code)
        return frame

    def set_look(self, name: str, table) -> None:
        import numpy as np

        data = np.ascontiguousarray(table, dtype=np.float32)
        _check(_need().sc_engine_look_set(self.handle, key(name), data.ctypes.data, data.shape[0]))

    def set_mask(self, name: str, rgba, luma: bool) -> None:
        import numpy as np

        data = np.ascontiguousarray(rgba, dtype=np.uint8)
        _check(_need().sc_engine_mask_set(self.handle, key(name), data.ctypes.data, data.shape[1], data.shape[0],
                                          int(luma)))

    def set_shader(self, name: str, hlsl: str | None) -> None:
        text = (hlsl or "").encode("utf-8")
        _check(_need().sc_engine_shader_set(self.handle, key(name), text or None, len(text)))

    def set_snapshot(self, snapshot: Snapshot) -> None:
        _check(_need().sc_engine_snapshot_set(self.handle, ctypes.byref(snapshot)))

    def attach_preview(self, index: int, hwnd: int, max_fps: int = 0, background: int = 0x000000) -> int:
        """Shows canvas ``index`` in the native window ``hwnd`` (int(widget.winId())), fitted with bars of
        ``background`` (0xRRGGBB). The window must stay open until :meth:`detach_preview`."""
        pid = ctypes.c_int()
        _check(_need().sc_engine_preview_attach(self.handle, index, ctypes.c_void_p(int(hwnd)), int(max_fps),
                                                int(background) & 0xFFFFFF, ctypes.byref(pid)))
        self._previews.add(pid.value)
        return pid.value

    def detach_preview(self, preview: int) -> None:
        """Stops the preview; returns once the engine has let go of the window, so it can close."""
        self._previews.discard(preview)
        _check(_need().sc_engine_preview_detach(self.handle, preview))

    def stats(self) -> dict:
        out = EngineStats()
        _check(_need().sc_engine_stats_get(self.handle, ctypes.byref(out)))
        drain_log()
        return out.as_dict()

    def memory_note(self) -> str:
        """What the engine holds for its sources, in words (sc_engine_memory_note), for the memory map line."""
        out = ctypes.create_string_buffer(512)
        _check(_need().sc_engine_memory_note(self.handle, out, len(out)))
        return out.value.decode("utf-8", "replace")

    def redraws_take(self, most: int = 16) -> dict[int, int]:
        """Which sources made a still bloom be redrawn since the last call, and how many times each, most first
        (source key -> redraws). The counts start again from zero after each call."""
        ids, counts, n = (ctypes.c_uint64 * most)(), (ctypes.c_uint32 * most)(), ctypes.c_int(0)
        _check(_need().sc_engine_redraws_take(self.handle, ids, counts, most, ctypes.byref(n)))
        return {int(ids[i]): int(counts[i]) for i in range(n.value)}

    def costs_take(self, most: int = 64) -> dict[int, float]:
        """What each source cost the engine's frame thread since the last call, most first (source key ->
        milliseconds of its own work on that source's pictures; not the graphics card's time). Next-level item 15:
        divide by the seconds between calls for "ms a second". Empty with SPRIGCAST_NO_SOURCE_COSTS=1."""
        ids, ms, n = (ctypes.c_uint64 * most)(), (ctypes.c_float * most)(), ctypes.c_int(0)
        _check(_need().sc_engine_costs_take(self.handle, ids, ms, most, ctypes.byref(n)))
        return {int(ids[i]): round(float(ms[i]), 3) for i in range(n.value)}

    def read_bgra(self, index: int) -> bytes:
        """Canvas ``index`` as BGRA bytes from a frame drawn after this call. Tests and screenshots only."""
        if index not in self._sizes:
            raise NativeError(-1, f"canvas {index} isn't set")
        w, h = self._sizes[index]
        out = ctypes.create_string_buffer(w * h * 4)
        _check(_need().sc_engine_canvas_read(self.handle, index, out, w, h))
        return out.raw

    def transition(self, index: int, previous: str | None, spec: TransitionSpec | None) -> None:
        """Starts a transition on canvas ``index`` from scene ``previous`` to the one it shows, timed by the
        engine from its next frame. None stops one that is running."""
        if previous is None or spec is None:
            _check(_need().sc_engine_canvas_transition(self.handle, index, 0, None))
        else:
            _check(_need().sc_engine_canvas_transition(self.handle, index, key(previous), ctypes.byref(spec)))

    def move(self, index: int, previous: str, seconds: float, spec: MoveSpec) -> None:
        """Starts a Move (move_spec) on canvas ``index`` from scene ``previous`` to the one it shows, ``seconds``
        long, timed as transition(). transition(index, None, None) stops it."""
        _check(_need().sc_engine_canvas_move(self.handle, index, key(previous), max(0.001, float(seconds)),
                                             ctypes.byref(spec)))

    def watch(self, index: int, width: int, height: int, max_fps: int = 0) -> None:
        """Have the engine copy canvas ``index`` back shrunk to width x height (premultiplied RGBA, as previews
        take it) at most ``max_fps`` times a second, without waiting on the card. 0 x 0 stops."""
        _check(_need().sc_engine_canvas_watch(self.handle, index, int(width), int(height), int(max_fps)))

    def missed(self, index: int) -> int:
        """How many frames so far canvas ``index`` was due a watched picture and got none, the card being behind."""
        if not hasattr(_need(), "sc_engine_canvas_missed"):
            return 0
        out = ctypes.c_uint64(0)
        _check(_need().sc_engine_canvas_missed(self.handle, index, ctypes.byref(out)))
        return int(out.value)

    def take(self, index: int, width: int, height: int) -> tuple[bytes, float] | None:
        """The newest watched picture of canvas ``index`` at width x height and the engine time it was drawn,
        or None when nothing newer has come back. Never waits."""
        seq = self._seen.setdefault(index, ctypes.c_uint64(0))
        size = width * height * 4
        out = self._take_buffers.get(index)
        if out is None or len(out) != size:  # kept per canvas: no new (zeroed) buffer every call, ~60 a second
            out = self._take_buffers[index] = ctypes.create_string_buffer(size)
        fresh, drawn = ctypes.c_int(0), ctypes.c_double(0.0)
        _check(_need().sc_engine_canvas_take(self.handle, index, out, width, height, ctypes.byref(seq),
                                             ctypes.byref(fresh), ctypes.byref(drawn)))
        return (out.raw, drawn.value) if fresh.value else None

    def take_into(self, index: int, buffer, width: int, height: int) -> tuple[int, int, int] | None:
        """Like take(), but fills ``buffer`` in place (any writable buffer of at least width x height x 4 bytes:
        a bytearray, a memoryview, a numpy array) instead of making new memory each time. Returns (width,
        height, picture number) when a newer picture came in, else None and the buffer is left untouched.
        Never waits. Reuse the buffer (render/picture_ring.py) so previews stop costing fresh pages."""
        size = int(width) * int(height) * 4
        view = memoryview(buffer).cast("B")
        if view.readonly or view.nbytes < size:
            raise ValueError(f"take_into needs a writable buffer of at least {size} bytes")
        seq = self._seen.setdefault(index, ctypes.c_uint64(0))
        fresh, drawn = ctypes.c_int(0), ctypes.c_double(0.0)
        out = (ctypes.c_char * size).from_buffer(view)
        try:
            _check(_need().sc_engine_canvas_take(self.handle, index, out, width, height, ctypes.byref(seq),
                                                 ctypes.byref(fresh), ctypes.byref(drawn)))
        finally:
            del out
            view.release()
        return (int(width), int(height), int(seq.value)) if fresh.value else None

    def set_output(self, index: int, slot: int, width: int, height: int, scale: str = "bilinear",
                   share: bool = False) -> None:
        """Have the engine make NV12 frames of canvas ``index`` at width x height (even) for an encoder, in
        output slot ``slot`` (0 .. ENGINE_OUTPUTS - 1), scaled the way Canvas.downscale says. 0 x 0 stops.
        share: the frames stay on the card as NV12 textures (take_texture) instead of coming back as bytes."""
        _check(_need().sc_engine_output_set(self.handle, index, slot, int(width), int(height),
                                            SCALE_MODES.get(scale, 0), OUTPUT_SHARE if share else 0))

    def device(self) -> tuple[int, int]:
        """The engine's Direct3D 11 device for an encoder session that takes its shared frames: (an
        ID3D11Device pointer with a reference of the caller's, see com_release; how many times the engine has
        rebuilt its device)."""
        device, rebuilds = ctypes.c_void_p(), ctypes.c_int(0)
        _check(_need().sc_engine_device(self.handle, ctypes.byref(device), ctypes.byref(rebuilds)))
        return device.value or 0, rebuilds.value

    def luid(self) -> tuple[int, int] | None:
        """The graphics card the engine draws on (see engine_luid)."""
        return engine_luid(self)

    def take_texture(self, index: int, slot: int) -> tuple[int, tuple | None, int]:
        """The oldest finished frame of a shared output: (state, frame, frames dropped so far). state 1: frame
        is (NV12 texture pointer with a reference of the caller's, pool id, entry, when it was drawn in
        time.perf_counter() seconds), the caller's until give_back; 0: none waiting; -1: this device can't
        share frames. Never waits."""
        texture, pool, entry = ctypes.c_void_p(), ctypes.c_uint64(0), ctypes.c_int(0)
        drawn, state, dropped = ctypes.c_double(0.0), ctypes.c_int(0), ctypes.c_uint64(0)
        _check(_need().sc_engine_output_take_texture(
            self.handle, index, slot, ctypes.byref(texture), ctypes.byref(pool), ctypes.byref(entry),
            ctypes.byref(drawn), ctypes.byref(state), ctypes.byref(dropped)))
        frame = (texture.value, pool.value, entry.value, drawn.value) if state.value == 1 else None
        return state.value, frame, dropped.value

    def give_back(self, index: int, slot: int, pool: int, entry: int) -> None:
        """Hands a shared frame's texture back to the engine to draw into again."""
        if self._handle:
            _need().sc_engine_output_give_back(self._handle, index, slot, pool, entry)

    def take_output(self, index: int, slot: int, width: int, height: int) -> tuple[bytearray, float, int] | None:
        """The oldest finished NV12 frame of an output: (data, when it was drawn in time.perf_counter()
        seconds, frames dropped so far), or None when none is waiting. Never waits."""
        size = width * height * 3 // 2
        data = _spare_buffer(size)
        fresh, drawn, dropped = ctypes.c_int(0), ctypes.c_double(0.0), ctypes.c_uint64(0)
        _check(_need().sc_engine_output_take(self.handle, index, slot, (ctypes.c_char * size).from_buffer(data),
                                             size, ctypes.byref(fresh), ctypes.byref(drawn), ctypes.byref(dropped)))
        return (data, drawn.value, dropped.value) if fresh.value else None

    def link_output(self, index: int, slot: int, writer: Writer, start: float, fps: tuple[int, int] | int,
                    last_pts: int = -1, keep: bool = False, fill_seconds: float = 0.0) -> None:
        """Hand every frame of a plain output straight to ``writer`` (of the output's size) on the engine's own thread,
        numbered from ``start`` (time.perf_counter() seconds of frame 0) at ``fps`` and going on after ``last_pts``.
        keep: frames are still queued for take_output (other outputs share this one). Linking the same writer
        again changes these and keeps the numbering. Raises NativeError when the output doesn't fit the writer."""
        num, den = (fps, 1) if isinstance(fps, int) else fps
        link = OutputLink(writer.handle_value(), float(start), int(num), int(den), int(last_pts), 1 if keep else 0,
                          float(fill_seconds))
        _check(_need().sc_engine_output_link(self.handle, index, slot, ctypes.byref(link)))

    def unlink_output(self, index: int, slot: int) -> tuple[int, bool]:
        """End an output's link after any frame being handed over: (the last frame number its writer took,
        -1 for none; whether it was still linked). Works on a stopped engine too."""
        last, linked = ctypes.c_int64(-1), ctypes.c_int(0)
        if self._handle:
            _check(_need().sc_engine_output_unlink(self._handle, index, slot, ctypes.byref(last), ctypes.byref(linked)))
        return last.value, bool(linked.value)

    def link_camera(self, index: int, slot: int, name: str, width: int, height: int, keep: bool = False) -> None:
        """Write every frame of a plain output into the virtual camera's shared block ``name`` (a width x height
        frame; a smaller output goes in the middle), on the engine's own thread. The engine maps the block itself and
        unmaps it when unlink_output (or another link) ends this one. Raises NativeError when it can't."""
        _check(_need().sc_engine_output_link_camera(self.handle, index, slot, name, int(width), int(height),
                                                    1 if keep else 0))

    def camera_frames(self, index: int, slot: int) -> int:
        """Frames the engine wrote into the camera's block since linking it (0: no camera link there)."""
        frames = ctypes.c_uint64(0)
        if self._handle:
            _check(_need().sc_engine_output_camera_frames(self._handle, index, slot, ctypes.byref(frames)))
        return frames.value

    def debug_fault(self, kind: int) -> None:
        """Crash gate checks (tests only): 1 exception, 2 access violation, 3 lost card, 4 a 3 s stuck frame."""
        _check(_need().sc_engine_debug_fault(self.handle, kind))

    def close(self, settle: float = 0.0) -> None:
        """``settle``: SprigCast runs on, so other threads get this long to finish a call they are in."""
        if self._handle:
            lib = _need()
            for preview in list(self._previews):
                lib.sc_engine_preview_detach(self._handle, preview)
            self._previews.clear()
            handle, self._handle = self._handle, ctypes.c_void_p()  # no call finds it from here on
            if settle:
                time.sleep(settle)
            lib.sc_engine_destroy(handle)
            drain_log()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


# ---- Video and sound files (phase 3) ------------------------------------------------------------------------------

MEDIA_STATES = ("playing", "paused", "stopped", "ended")  # SC_MEDIA_PLAYING ...
(MEDIA_PLAY, MEDIA_PAUSE, MEDIA_RESTART, MEDIA_STOP, MEDIA_SEEK, MEDIA_SLEEP, MEDIA_WAKE, MEDIA_HIDE, MEDIA_SHOW,
 MEDIA_RESPEED, MEDIA_START, MEDIA_CLOSE) = range(1, 13)
MEDIA_NO_PICTURE, MEDIA_PICTURE, MEDIA_BLANK, MEDIA_TOO_SMALL = range(4)
_FORMAT_NAMES = {code: name for name, code in FORMATS.items()}
FFMPEG_LIBRARIES = ("avutil", "avcodec", "avformat", "swscale", "swresample")


class MediaOptions(ctypes.Structure):
    _fields_ = [("loop", ctypes.c_int), ("clear_on_end", ctypes.c_int), ("restart_on_show", ctypes.c_int),
                ("speed", ctypes.c_float)]


class MediaInfo(ctypes.Structure):
    """include/sprigcore.h sc_media_info."""

    _fields_ = [("state", ctypes.c_int), ("has_video", ctypes.c_int), ("width", ctypes.c_int),
                ("height", ctypes.c_int), ("hidden", ctypes.c_int), ("thread", ctypes.c_int),
                ("faulted", ctypes.c_int), ("replaying", ctypes.c_int), ("position", ctypes.c_double),
                ("duration", ctypes.c_double), ("speed", ctypes.c_double), ("decoded", ctypes.c_uint64),
                ("passes", ctypes.c_uint64), ("picture_bytes", ctypes.c_uint64), ("status", ctypes.c_char * 96),
                ("hardware", ctypes.c_int), ("given_width", ctypes.c_int), ("given_height", ctypes.c_int),
                ("hdr", ctypes.c_int), ("reader", ctypes.c_int)]

    @property
    def state_name(self) -> str:
        return MEDIA_STATES[self.state] if 0 <= self.state < len(MEDIA_STATES) else "stopped"

    @property
    def status_text(self) -> str:
        return self.status.decode("utf-8", "replace")


class MediaLook(ctypes.Structure):
    """include/sprigcore.h sc_media_look."""

    _fields_ = [("serial", ctypes.c_uint32), ("width", ctypes.c_int32), ("height", ctypes.c_int32),
                ("left", ctypes.c_int32), ("top", ctypes.c_int32), ("right", ctypes.c_int32),
                ("bottom", ctypes.c_int32), ("brightest", ctypes.c_int32)]


class MediaLive(ctypes.Structure):
    """include/sprigcore.h sc_media_live: how a camera's or phone's live pictures and sound are coming."""

    _fields_ = [("live", ctypes.c_int), ("sound", ctypes.c_int), ("fps", ctypes.c_double),
                ("pictures", ctypes.c_uint64), ("shown", ctypes.c_uint64), ("since_picture_ms", ctypes.c_double),
                ("sound_waiting_ms", ctypes.c_double), ("cushion_ms", ctypes.c_double),
                ("sound_ran_dry", ctypes.c_uint64), ("sync_measured", ctypes.c_int),
                ("sound_behind_ms", ctypes.c_double)]


class MediaPicture(ctypes.Structure):
    _fields_ = [("format", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int), ("stride", ctypes.c_int),
                ("matrix", ctypes.c_int), ("full_range", ctypes.c_int), ("bytes", ctypes.c_uint64),
                ("time", ctypes.c_double)]


class OutputLink(ctypes.Structure):
    """include/sprigcore.h sc_output_link."""

    _fields_ = [("writer", ctypes.c_void_p), ("start", ctypes.c_double), ("fps_num", ctypes.c_int),
                ("fps_den", ctypes.c_int), ("last_pts", ctypes.c_int64), ("keep", ctypes.c_int),
                ("fill_seconds", ctypes.c_double)]


class WriterConfig(ctypes.Structure):
    """include/sprigcore.h sc_writer_config."""

    _fields_ = [("target", ctypes.c_char_p), ("format", ctypes.c_char_p), ("video_codec", ctypes.c_char_p),
                ("video_options", ctypes.c_char_p), ("width", ctypes.c_int), ("height", ctypes.c_int),
                ("fps_num", ctypes.c_int), ("fps_den", ctypes.c_int), ("video_kbps", ctypes.c_int),
                ("keyframe_frames", ctypes.c_int), ("audio_tracks", ctypes.c_int), ("audio_kbps", ctypes.c_int),
                ("queue_frames", ctypes.c_int), ("format_options", ctypes.c_char_p),
                ("track_titles", ctypes.c_char_p), ("b_frames", ctypes.c_int), ("d3d11_device", ctypes.c_void_p),
                ("packets", ctypes.c_int)]


class WriterPacket(ctypes.Structure):
    """include/sprigcore.h sc_writer_packet."""

    _fields_ = [("track", ctypes.c_int), ("keyframe", ctypes.c_int), ("pts", ctypes.c_int64), ("dts", ctypes.c_int64),
                ("tb_num", ctypes.c_int), ("tb_den", ctypes.c_int), ("size", ctypes.c_int)]


class WriterStats(ctypes.Structure):
    """include/sprigcore.h sc_writer_stats."""

    _fields_ = [("state", ctypes.c_int), ("queued", ctypes.c_int), ("frames_in", ctypes.c_uint64),
                ("frames_written", ctypes.c_uint64), ("frames_dropped", ctypes.c_uint64), ("bytes", ctypes.c_uint64),
                ("write_seconds", ctypes.c_double), ("longest_write", ctypes.c_double), ("error", ctypes.c_char * 256),
                ("last_pts", ctypes.c_int64), ("frames_late", ctypes.c_uint64), ("frames_repeated", ctypes.c_uint64),
                ("on_card", ctypes.c_int), ("recoveries", ctypes.c_int), ("encode_seconds", ctypes.c_double)]

    @property
    def state_name(self) -> str:
        return WRITER_STATES[self.state] if 0 <= self.state < len(WRITER_STATES) else "failed"

    @property
    def error_text(self) -> str:
        return self.error.decode("utf-8", "replace")


WRITER_STATES = ("opening", "running", "finished", "failed")


class EsendConfig(ctypes.Structure):
    """include/sprigcore.h sc_esend_config."""

    _fields_ = [("url", ctypes.c_char_p), ("videos", ctypes.POINTER(ctypes.c_void_p)), ("video_count", ctypes.c_int),
                ("audio_header", ctypes.c_char_p), ("audio_header_size", ctypes.c_int),
                ("audio_rate", ctypes.c_int), ("audio_channels", ctypes.c_int), ("audio_kbps", ctypes.c_int),
                ("connect_timeout_ms", ctypes.c_int), ("send_timeout_ms", ctypes.c_int)]


class EsendStats(ctypes.Structure):
    """include/sprigcore.h sc_esend_stats."""

    _fields_ = [("state", ctypes.c_int), ("packets", ctypes.c_uint64), ("bytes", ctypes.c_uint64),
                ("backlog_bytes", ctypes.c_uint64), ("send_seconds", ctypes.c_double),
                ("longest_send", ctypes.c_double), ("error", ctypes.c_char * 256)]

    @property
    def state_name(self) -> str:
        return LINK_STATES[self.state] if 0 <= self.state < len(LINK_STATES) else "failed"

    @property
    def error_text(self) -> str:
        return self.error.decode("utf-8", "replace")


class LinkConfig(ctypes.Structure):
    """include/sprigcore.h sc_link_config."""

    _fields_ = [("url", ctypes.c_char_p), ("format", ctypes.c_char_p), ("kbps", ctypes.c_int),
                ("delay_s", ctypes.c_double), ("max_backlog_s", ctypes.c_double),
                ("resume_backlog_s", ctypes.c_double), ("connect_timeout_ms", ctypes.c_int),
                ("send_timeout_ms", ctypes.c_int), ("behind_s", ctypes.c_double), ("place", ctypes.c_char_p)]


class LinkStats(ctypes.Structure):
    """include/sprigcore.h sc_link_stats."""

    _fields_ = [("state", ctypes.c_int), ("congested", ctypes.c_int), ("frames", ctypes.c_uint64),
                ("dropped", ctypes.c_uint64), ("bytes", ctypes.c_uint64), ("backlog_bytes", ctypes.c_uint64),
                ("delayed", ctypes.c_int), ("send_seconds", ctypes.c_double), ("longest_send", ctypes.c_double),
                ("behind_seconds", ctypes.c_double), ("first_seconds", ctypes.c_double),
                ("error", ctypes.c_char * 256)]

    @property
    def state_name(self) -> str:
        return LINK_STATES[self.state] if 0 <= self.state < len(LINK_STATES) else "failed"

    @property
    def error_text(self) -> str:
        return self.error.decode("utf-8", "replace")


LINK_STATES = ("connecting", "ready", "live", "finished", "failed")


class FileConfig(ctypes.Structure):
    """include/sprigcore.h sc_file_config."""

    _fields_ = [("path", ctypes.c_char_p), ("format", ctypes.c_char_p), ("format_options", ctypes.c_char_p),
                ("tracks", ctypes.c_uint), ("split_seconds", ctypes.c_double), ("split_bytes", ctypes.c_uint64)]


class FileStats(ctypes.Structure):
    """include/sprigcore.h sc_file_stats."""

    _fields_ = [("state", ctypes.c_int), ("parts", ctypes.c_int), ("bytes", ctypes.c_uint64),
                ("queued_bytes", ctypes.c_uint64), ("seconds", ctypes.c_double), ("write_seconds", ctypes.c_double),
                ("longest_write", ctypes.c_double), ("error", ctypes.c_char * 256)]

    @property
    def state_name(self) -> str:
        return FILE_STATES[self.state] if 0 <= self.state < len(FILE_STATES) else "failed"

    @property
    def error_text(self) -> str:
        return self.error.decode("utf-8", "replace")


FILE_STATES = ("waiting", "writing", "paused", "finished", "failed")
WRITER_DROPPED, WRITER_REFUSED, WRITER_LATE = 1, 2, 3


MIXER_BLOCK = 1024  # SC_MIXER_BLOCK
MIXER_TRACKS = ("stream", "recording", "vod", "voice", "clips", "track4", "track5", "clean")  # SC_TRACK_* order
MIXER_MONITOR = -1  # SC_MIXER_MONITOR
MIXER_SOURCE_TAP = 1000  # SC_MIXER_SOURCE_TAP
MIXER_SOURCE_RAW_TAP = 2000000  # SC_MIXER_SOURCE_RAW_TAP: + a sound, before its filters
MIXER_MASTER = 0  # SC_MIXER_MASTER


class MixerSourceSettings(ctypes.Structure):
    _fields_ = [("gain", ctypes.c_float), ("mono", ctypes.c_int), ("balance", ctypes.c_float),
                ("delay_ms", ctypes.c_int), ("tracks", ctypes.c_uint32), ("monitor", ctypes.c_int),
                ("voice", ctypes.c_int), ("bloom_out", ctypes.c_int), ("monitor_db", ctypes.c_float)]


class MixerDucking(ctypes.Structure):
    _fields_ = [("enabled", ctypes.c_int), ("amount_db", ctypes.c_float), ("threshold_db", ctypes.c_float),
                ("attack_ms", ctypes.c_float), ("release_ms", ctypes.c_float), ("hold_ms", ctypes.c_float)]


class MixerLevel(ctypes.Structure):
    _fields_ = [("peak_db", ctypes.c_float), ("rms_db", ctypes.c_float), ("level", ctypes.c_float),
                ("underruns", ctypes.c_uint64)]


FILTER_GAIN, FILTER_NOISE_GATE, FILTER_COMPRESSOR, FILTER_LIMITER, FILTER_INVERT, FILTER_DUCKING, FILTER_GRAPH = range(1, 8)
FILTER_VOICE = 8  # while has_voice_filter()


class MixerFilter(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_int), ("follow", ctypes.c_int), ("p", ctypes.c_float * 6)]


CAPTURE_STATES = ("starting", "capturing", "not found", "lost", "failed")  # SC_CAPTURE_*
CAPTURE_TEST_TONE = "sprigcast-test-tone"


class CaptureStats(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("channels", ctypes.c_int), ("rate", ctypes.c_int),
                ("frames", ctypes.c_uint64), ("gaps", ctypes.c_uint64), ("device", ctypes.c_wchar * 128),
                ("error", ctypes.c_char * 256)]


class VisualLook(ctypes.Structure):
    _fields_ = [("style", ctypes.c_int), ("bars", ctypes.c_int), ("smoothing", ctypes.c_double),
                ("sensitivity", ctypes.c_double), ("mirror", ctypes.c_int), ("color", ctypes.c_double * 4),
                ("peak", ctypes.c_double * 4)]


VISUAL_SIZE = (1280, 400)  # include/sprigcore.h SC_VISUAL_WIDTH, SC_VISUAL_HEIGHT
VISUAL_STYLES = ("bars", "wave", "circle", "line")  # SC_VISUAL_* in order


class PlaybackStats(ctypes.Structure):
    _fields_ = [("state", ctypes.c_int), ("channels", ctypes.c_int), ("rate", ctypes.c_int),
                ("frames", ctypes.c_uint64), ("underruns", ctypes.c_uint64), ("dropped", ctypes.c_uint64),
                ("device", ctypes.c_wchar * 128), ("error", ctypes.c_char * 256)]


PLAYBACK_TEST_SINK = "sprigcast-test-sink"


def _media_sigs() -> dict:
    c_int, vp = ctypes.c_int, ctypes.c_void_p
    text = ctypes.c_char_p
    return {
        "sc_preview_keep": (c_int, [vp, vp, c_int, c_int, ctypes.POINTER(c_int), ctypes.POINTER(c_int)]),
        "sc_media_ffmpeg_load": (c_int, [text, text, text, text, text]),
        "sc_media_ffmpeg_ready": (c_int, []),
        "sc_media_create": (c_int, [c_int, ctypes.POINTER(vp)]),
        "sc_media_destroy": (None, [vp]),
        "sc_media_set_options": (c_int, [vp, ctypes.POINTER(MediaOptions)]),
        "sc_media_set_file": (c_int, [vp, text, c_int, c_int]),
        "sc_media_ffmpeg_load_devices": (c_int, [text]),
        "sc_media_set_device": (c_int, [vp, text, text, c_int, c_int]),
        "sc_media_set_mirror": (c_int, [vp, c_int]),
        "sc_media_set_delay": (c_int, [vp, ctypes.c_double]),
        "sc_media_control": (c_int, [vp, c_int, ctypes.c_double]),
        "sc_media_set_crop": (c_int, [vp, c_int, c_int, c_int, c_int]),
        "sc_media_set_look": (c_int, [vp, c_int]),
        "sc_media_set_hold": (c_int, [vp, c_int]),
        "sc_media_look_get": (c_int, [vp, ctypes.POINTER(MediaLook)]),
        "sc_media_set_shrink": (c_int, [vp, ctypes.c_float]),
        "sc_media_info_get": (c_int, [vp, ctypes.POINTER(MediaInfo)]),
        "sc_media_live_get": (c_int, [vp, ctypes.POINTER(MediaLive)]),
        "sc_media_cpu_seconds": (c_int, [vp, ctypes.POINTER(ctypes.c_double)]),
        "sc_media_video_frame": (c_int, [vp, ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(MediaPicture), vp,
                                         ctypes.c_size_t]),
        "sc_media_read_audio": (c_int, [vp, vp, c_int, c_int]),
        "sc_media_set_picture": (c_int, [vp, c_int, c_int, c_int, c_int]),
        "sc_media_set_decode": (c_int, [vp, c_int]),
        "sc_media_debug_fault": (c_int, [vp, c_int]),
        "sc_writer_open": (c_int, [ctypes.POINTER(WriterConfig), ctypes.POINTER(vp)]),
        "sc_writer_video": (c_int, [vp, vp, c_int, ctypes.c_int64]),
        "sc_writer_video_span": (c_int, [vp, vp, c_int, ctypes.c_int64, ctypes.c_int64]),
        "sc_writer_audio": (c_int, [vp, c_int, vp, c_int]),
        "sc_writer_finish": (c_int, [vp]),
        "sc_writer_wait": (c_int, [vp, c_int]),
        "sc_writer_stats_get": (c_int, [vp, ctypes.POINTER(WriterStats)]),
        "sc_writer_destroy": (None, [vp]),
        "sc_writer_packet_take": (c_int, [vp, ctypes.POINTER(WriterPacket), vp, c_int]),
        "sc_writer_set_bitrate": (c_int, [vp, c_int, c_int, c_int]),
        "sc_writer_keyframe": (c_int, [vp]),
        "sc_writer_captions": (c_int, [vp, ctypes.c_char_p, c_int]),
        "sc_link_open": (c_int, [vp, ctypes.POINTER(LinkConfig), ctypes.POINTER(vp)]),
        "sc_link_stats_get": (c_int, [vp, ctypes.POINTER(LinkStats)]),
        "sc_link_finish": (c_int, [vp]),
        "sc_link_destroy": (None, [vp]),
        "sc_esend_open": (c_int, [ctypes.POINTER(EsendConfig), ctypes.POINTER(vp)]),
        "sc_esend_packet": (c_int, [vp, c_int, text, c_int, ctypes.c_int64, ctypes.c_int64, c_int, c_int, c_int]),
        "sc_esend_stats_get": (c_int, [vp, ctypes.POINTER(EsendStats)]),
        "sc_esend_finish": (c_int, [vp]),
        "sc_esend_destroy": (None, [vp]),
        "sc_file_open": (c_int, [vp, ctypes.POINTER(FileConfig), ctypes.POINTER(vp)]),
        "sc_file_pause": (c_int, [vp]),
        "sc_file_resume": (c_int, [vp]),
        "sc_file_chapter": (c_int, [vp, ctypes.c_char_p, ctypes.POINTER(ctypes.c_double)]),
        "sc_file_finish": (c_int, [vp]),
        "sc_file_stats_get": (c_int, [vp, ctypes.POINTER(FileStats)]),
        "sc_file_part": (c_int, [vp, c_int, ctypes.c_char_p, c_int, ctypes.POINTER(ctypes.c_double),
                                 ctypes.POINTER(c_int)]),
        "sc_file_part_chapter": (c_int, [vp, c_int, c_int, ctypes.POINTER(ctypes.c_int64),
                                         ctypes.POINTER(ctypes.c_int64), ctypes.c_char_p, c_int]),
        "sc_file_stop": (c_int, [vp]),
        "sc_writer_keep": (c_int, [vp, ctypes.c_double, ctypes.c_char_p]),
        "sc_writer_kept": (c_int, [vp, ctypes.POINTER(ctypes.c_double), ctypes.POINTER(c_int)]),
        "sc_writer_hand_out": (c_int, [vp, c_int]),
        "sc_clip_snapshot": (c_int, [vp, ctypes.POINTER(vp)]),
        "sc_clip_write": (c_int, [vp, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]),
        "sc_clip_destroy": (None, [vp]),
        "sc_file_destroy": (None, [vp]),
        "sc_mixer_create": (c_int, [c_int, ctypes.POINTER(vp)]),
        "sc_mixer_destroy": (None, [vp]),
        "sc_mixer_source_add": (c_int, [vp, ctypes.POINTER(MixerSourceSettings), ctypes.POINTER(c_int)]),
        "sc_mixer_source_set": (c_int, [vp, c_int, ctypes.POINTER(MixerSourceSettings)]),
        "sc_mixer_source_remove": (c_int, [vp, c_int]),
        "sc_mixer_source_push": (c_int, [vp, c_int, vp, c_int]),
        "sc_mixer_source_cushion": (c_int, [vp, c_int, c_int]),
        "sc_mixer_source_media": (c_int, [vp, c_int, vp, c_int]),
        "sc_mixer_set_ducking": (c_int, [vp, ctypes.POINTER(MixerDucking)]),
        "sc_mixer_push_set": (c_int, [vp, c_int, c_int, c_int]),
        "sc_mixer_push_key": (c_int, [vp, c_int]),
        "sc_mixer_tap_add": (c_int, [vp, ctypes.POINTER(c_int), c_int, ctypes.POINTER(c_int)]),
        "sc_mixer_tap_remove": (c_int, [vp, c_int]),
        "sc_mixer_tap_take": (c_int, [vp, c_int, vp, c_int, ctypes.POINTER(ctypes.c_int64),
                                      ctypes.POINTER(ctypes.c_uint64)]),
        "sc_mixer_tap_writer": (c_int, [vp, c_int, vp]),
        "sc_mixer_tap_go": (c_int, [vp, c_int]),
        "sc_mixer_tap_pause": (c_int, [vp, c_int, c_int]),
        "sc_mixer_tick": (c_int, [vp, c_int]),
        "sc_mixer_wait": (c_int, [vp, ctypes.c_int64, c_int, ctypes.POINTER(ctypes.c_int64)]),
        "sc_mixer_levels": (c_int, [vp, c_int, ctypes.POINTER(MixerLevel)]),
        "sc_mixer_source_filters": (c_int, [vp, c_int, ctypes.POINTER(MixerFilter), c_int]),
        "sc_mixer_source_filters_text": (c_int, [vp, c_int, ctypes.POINTER(MixerFilter), ctypes.POINTER(text), c_int]),
        "sc_mixer_source_filters_latency": (c_int, [vp, c_int, ctypes.POINTER(c_int)]),
        "sc_mixer_ffmpeg_load_filters": (c_int, [text, text]),
        "sc_mixer_ffmpeg_filters_ready": (c_int, []),
        "sc_capture_open": (c_int, [vp, c_int, ctypes.c_wchar_p, c_int, ctypes.POINTER(vp)]),
        "sc_audio_windows_ducking": (c_int, [c_int]),
        "sc_capture_stats_get": (c_int, [vp, ctypes.POINTER(CaptureStats)]),
        "sc_capture_pause": (c_int, [vp] + [ctypes.POINTER(ctypes.c_double)] * 3),
        "sc_capture_close": (None, [vp]),
        "sc_capture_set_apps": (c_int, [vp, ctypes.POINTER(ctypes.c_uint32), c_int]),
        "sc_playback_open": (c_int, [vp, c_int, ctypes.c_wchar_p, ctypes.POINTER(vp)]),
        "sc_playback_stats_get": (c_int, [vp, ctypes.POINTER(PlaybackStats)]),
        "sc_playback_close": (None, [vp]),
        "sc_playback_open_direct": (c_int, [ctypes.c_wchar_p, ctypes.POINTER(vp)]),
        "sc_capture_direct": (c_int, [vp, vp, ctypes.c_float]),
        "sc_asio_drivers": (c_int, [ctypes.c_wchar_p, c_int]),
        "sc_asio_channels": (c_int, [ctypes.c_wchar_p, ctypes.c_wchar_p, c_int]),
        "sc_visual_open": (c_int, [vp, c_int, c_int, ctypes.POINTER(vp)]),
        "sc_visual_listen": (c_int, [vp, c_int]),
        "sc_visual_set_look": (c_int, [vp, ctypes.POINTER(VisualLook)]),
        "sc_visual_push": (c_int, [vp, vp, c_int]),
        "sc_visual_step": (c_int, [vp, ctypes.c_double]),
        "sc_visual_values": (c_int, [vp, vp, c_int, vp, c_int]),
        "sc_visual_draw": (c_int, [vp, vp, c_int, vp, c_int, vp]),
        "sc_visual_frame": (c_int, [vp, ctypes.POINTER(ctypes.c_uint64), vp]),
        "sc_visual_close": (None, [vp]),
    }


OTHERS = 2  # sc_capture_open's loopback: every sound on the PC but this process's own
APPS = 3  # sc_capture_open's loopback: the sound of the apps SoundCapture.set_apps names (App Sound)


@functools.cache
def _media_lib():
    """The library with the media player: sprigcore.dll on Windows; libsprigcore.dylib / .so elsewhere (parts_path:
    the parts without Direct3D, also built for the checks in tests/test_native_media.py)."""
    lib = _lib()
    if lib is not None or sys.platform == "win32":
        return lib
    path = str(parts_path())
    if not Path(path).is_file():
        if native_parts():
            log.info("engine parts: %s isn't there; Python plays files and writes, and there is no sound mix", path)
        return None
    try:
        lib = ctypes.CDLL(path)
        sigs = {"sc_interface_version": (ctypes.c_int, []), "sc_last_error": (ctypes.c_char_p, []),
                "sc_log_drain": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_int]), **_media_sigs()}
        for name, (restype, argtypes) in sigs.items():
            if name in _MAY_LACK and not hasattr(lib, name):
                continue
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = restype, argtypes
    except (OSError, AttributeError) as e:
        log.warning("native media: couldn't load %s (%s)", path, e)
        return None
    if lib.sc_interface_version() != INTERFACE_VERSION:
        log.warning("native media: %s is interface %d, not %d; Python plays files and writes, and there is no sound mix", path,
                    lib.sc_interface_version(), INTERFACE_VERSION)
        return None
    log.info("engine parts: %s loaded (files, sound mixing and writers on the engine's threads; nothing drawn)",
             Path(path).name)
    return lib


def preview_keep(data, kept, width: int, height: int) -> tuple[tuple[int, int, int, int] | None, bool] | None:
    """A preview's picture (RGBA, any buffer) put into `kept` (a writable buffer) as BGRA: the box that changed
    (left, top, right, bottom; None when it is the same picture) and whether nothing in it is see-through. None when
    the engine's library can't (not built, or older)."""
    lib = _media_lib()
    if lib is None or not hasattr(lib, "sc_preview_keep"):
        return None
    import numpy as np

    size = width * height * 4
    theirs, mine = np.frombuffer(data, np.uint8), np.frombuffer(kept, np.uint8)
    if theirs.size < size or mine.size < size or not mine.flags.writeable:
        return None
    box, solid = (ctypes.c_int * 4)(), ctypes.c_int(0)
    code = lib.sc_preview_keep(theirs.ctypes.data, mine.ctypes.data, width, height, box, ctypes.byref(solid))
    if code < 0:
        return None
    return (tuple(box) if code else None), bool(solid.value)


def ffmpeg_libraries() -> list[str] | None:
    """The FFmpeg library files PyAV brought with it (site-packages/av.libs), in FFMPEG_LIBRARIES order, or None
    when they can't be found. The engine loads these same files: SprigCast ships one FFmpeg."""
    try:
        import av
    except Exception:  # noqa: BLE001 (no PyAV: the Python player can't play either)
        return None
    found = [_ffmpeg_file(av, name) for name in FFMPEG_LIBRARIES]
    return None if None in found else found


@functools.cache  # the files don't move while running: looking again at each stream start held a frame (see below)
def _ffmpeg_file(av, name: str) -> str | None:
    """The engine asks at every encoder start; on a hard drive with little memory free the folder look held the
    engine 28 frames at go-live (Mikedog151, 2026-11-25), so the answer is kept."""
    package = Path(av.__file__).resolve().parent
    # av.libs: Windows and Linux wheels; av/.dylibs: macOS wheels (delocate puts the libraries there).
    for folder in (package.parent / "av.libs", package / ".dylibs", package, package.parent):
        hits = sorted(str(p) for pattern in (f"{name}-*.dll", f"lib{name}-*.so*", f"lib{name}.*.dylib")
                      for p in folder.glob(pattern))
        if hits:
            return hits[0]
    return None


def has_voice_filter() -> bool:
    """Whether the engine's mixer has FILTER_VOICE (an older library doesn't)."""
    return media_ready() and hasattr(_media_lib(), "sc_mixer_source_filters_latency")


@functools.cache
def sound_filters_ready() -> bool:
    """True once the engine's mixer can run FFmpeg's audio filters itself (equalizer, RNNoise, low cut...: PyAV's
    libavfilter loaded). SPRIGCAST_NO_NATIVE_FILTERS=1 leaves every filter chain to Python, as before."""
    if os.environ.get("SPRIGCAST_NO_NATIVE_FILTERS") or not media_ready():
        return False
    try:
        import av
    except Exception:  # noqa: BLE001
        return False
    paths = [_ffmpeg_file(av, "avfilter"), _ffmpeg_file(av, "avutil")]
    if None in paths:
        log.warning("sound filters: PyAV's libavfilter wasn't found; filters like the equalizer run in Python")
        return False
    lib = _media_lib()
    code = lib.sc_mixer_ffmpeg_load_filters(*(p.encode("utf-8") for p in paths))
    if code != SC_OK:
        log.warning("sound filters: %s; filters like the equalizer run in Python",
                    lib.sc_last_error().decode("utf-8", "replace") or ERRORS.get(code, code))
    drain_log()
    return code == SC_OK


@functools.cache
def camera_ready() -> bool:
    """True once the engine's player can open cameras: FFmpeg's input devices (PyAV's libavdevice) loaded."""
    if not media_ready():
        return False
    try:
        import av
    except Exception:  # noqa: BLE001
        return False
    path = _ffmpeg_file(av, "avdevice")
    if path is None:
        log.warning("native camera: PyAV's libavdevice wasn't found; cameras are read in Python")
        return False
    lib = _media_lib()
    code = lib.sc_media_ffmpeg_load_devices(path.encode("utf-8"))
    if code != SC_OK:
        log.warning("native camera: %s; cameras are read in Python",
                    lib.sc_last_error().decode("utf-8", "replace") or ERRORS.get(code, code))
    drain_log()
    return code == SC_OK


def use_native_camera() -> bool:
    """True when cameras are read by the engine's own player with the native engine: Windows (DirectShow, SprigCast's
    own reader or FFmpeg's), a Mac (FFmpeg's AVFoundation) and Linux (SprigCast's own V4L2 reader: PyAV's FFmpeg
    there has no V4L2 input), decoded on the engine's thread, never through Python. SPRIGCAST_NO_NATIVE_CAMERA=1
    keeps reading them in Python."""
    return (sys.platform in ("win32", "darwin", "linux") and engine_choice() == "native" and not os.environ.get(
        "SPRIGCAST_NO_NATIVE_CAMERA") and camera_ready())


@functools.cache
def media_ready() -> bool:
    """True once the engine has loaded FFmpeg and can play files itself. Asked once: a miss means the Python
    player for this run."""
    lib = _media_lib()
    if lib is None:
        return False
    if lib.sc_media_ffmpeg_ready():
        return True
    paths = ffmpeg_libraries()
    if paths is None:
        log.warning("native media: PyAV's FFmpeg libraries weren't found; Python plays video and sound files")
        return False
    code = lib.sc_media_ffmpeg_load(*(p.encode("utf-8") for p in paths))
    if code != SC_OK:
        log.warning("native media: %s; Python plays video and sound files",
                    lib.sc_last_error().decode("utf-8", "replace") or ERRORS.get(code, code))
    drain_log()
    return code == SC_OK


def use_native_capture() -> bool:
    """True when windows and displays are captured by the engine itself (SPRIGCAST_ENGINE=native, on Windows);
    SPRIGCAST_NO_NATIVE_CAPTURE_VIDEO=1 keeps the capture in Python (windows-capture)."""
    return (sys.platform == "win32" and engine_choice() == "native" and not os.environ.get(
        "SPRIGCAST_NO_NATIVE_CAPTURE_VIDEO") and available())


def use_native_media() -> bool:
    """True when the engine's own player plays files (native_parts) and it could load FFmpeg."""
    return native_parts() and media_ready()


class MediaPlayer:
    """One video, GIF or sound file played by the engine (include/sprigcore.h sc_media): a thread of the engine's
    own decodes ahead, and :meth:`video_frame` and :meth:`read_audio` take what is due on the file's clock. Every
    method is safe from any thread, and none waits for the decoder."""

    def __init__(self, playing: bool = True):
        if not media_ready():
            raise NativeError(-2, "the engine's media player isn't available")
        self._lib = _media_lib()
        handle = ctypes.c_void_p()
        _check(self._lib.sc_media_create(int(playing), ctypes.byref(handle)))
        self._handle = handle
        self._lock = __import__("threading").Lock()  # close() against a call still using the handle
        self._capacity = 0
        self._picture = MediaPicture()
        self._seen = ctypes.c_uint64(0)  # the picture video_frame took last (the engine keeps its own)

    def _call(self, fn, *args) -> int:
        with self._lock:
            if not self._handle:
                raise NativeError(-1, "the player is closed")
            return fn(self._handle, *args)

    def set_options(self, loop: bool, clear_on_end: bool, restart_on_show: bool, speed: float) -> None:
        options = MediaOptions(int(bool(loop)), int(bool(clear_on_end)), int(bool(restart_on_show)), float(speed))
        _check(self._call(self._lib.sc_media_set_options, ctypes.byref(options)))

    def set_picture(self, order: str = "", limit: tuple[int, int] = (0, 0), grow: bool = False) -> None:
        """Before :meth:`set_file`: every picture in ``order`` ("RGBA" or "BGRA", straight alpha; "" as the
        file has them), and videos bigger than ``limit`` shrunk to fit it while decoding ((0, 0) = 1920 a
        side). ``grow`` also enlarges smaller ones to fit it."""
        _check(self._call(self._lib.sc_media_set_picture, {"": 0, "RGBA": 1, "BGRA": 2}[order], int(limit[0]),
                          int(limit[1]), int(grow)))

    def set_decode(self, hardware: bool) -> None:
        """Before :meth:`set_file`: decode videos on the graphics card where it can (info().hardware says when it
        does), else on the CPU."""
        _check(self._call(self._lib.sc_media_set_decode, int(hardware)))

    def set_file(self, path: str, video: bool, playing: bool) -> None:
        _check(self._call(self._lib.sc_media_set_file, str(path).encode("utf-8"), int(video), int(playing)))

    def set_device(self, format_name: str, choices, fps: int = 0, mirror: bool = False) -> None:
        """A camera instead of a file (sc_media_set_device): ``choices`` are (input name, options) to try in turn,
        best first, options as {"video_size": "1280x720", ...} or "key=value:key=value"."""
        lines = []
        for name, options in choices:
            if isinstance(options, dict):
                options = ":".join(f"{k}={v}" for k, v in options.items())
            lines.append(f"{name}\t{options}" if options else str(name))
        _check(self._call(self._lib.sc_media_set_device, format_name.encode("utf-8"), "\n".join(lines).encode("utf-8"),
                          max(0, int(fps)), int(bool(mirror))))

    def set_mirror(self, mirror: bool) -> None:
        self._call(self._lib.sc_media_set_mirror, int(bool(mirror)))

    def set_delay(self, seconds: float) -> None:
        """A camera's pictures shown this long after they came (at most 1 s): see sources/camera.py delay_ms."""
        _check(self._call(self._lib.sc_media_set_delay, max(0.0, float(seconds))))

    def control(self, what: int, value: float = 0.0) -> None:
        _check(self._call(self._lib.sc_media_control, what, float(value)))

    def set_crop(self, left: int = 0, top: int = 0, right: int = 0, bottom: int = 0) -> None:
        """A camera's pictures with these edges left off, from its next picture (sc_media_set_crop)."""
        _check(self._call(self._lib.sc_media_set_crop, int(left), int(top), int(right), int(bottom)))

    def set_hold(self, hold: bool) -> None:
        """A camera's pictures decoded but not shown while held: the one on screen stays (sc_media_set_hold)."""
        _check(self._call(self._lib.sc_media_set_hold, int(bool(hold))))

    def set_look(self, dark: int) -> None:
        """Have a camera's pictures looked at for black edges (luma under ``dark``); 0 stops. See :meth:`look`."""
        _check(self._call(self._lib.sc_media_set_look, int(dark)))

    def look(self) -> MediaLook:
        """The newest look (sc_media_look_get): ``serial`` 0 until there is one."""
        look = MediaLook()
        _check(self._call(self._lib.sc_media_look_get, ctypes.byref(look)))
        return look

    def set_shrink(self, shrink: float) -> None:
        self._call(self._lib.sc_media_set_shrink, float(shrink))

    def info(self) -> MediaInfo:
        info = MediaInfo()
        _check(self._call(self._lib.sc_media_info_get, ctypes.byref(info)))
        return info

    def live_health(self) -> dict | None:
        """How a camera's or phone's pictures and sound are coming (sc_media_live_get), for its health line: live,
        fps, pictures, shown, since_picture_ms, sound, sound_waiting_ms, cushion_ms, sound_ran_dry and
        sound_behind_ms (None until measured). None when SPRIGCAST_NO_PHONE_HEALTH=1."""
        if os.environ.get("SPRIGCAST_NO_PHONE_HEALTH") == "1":
            return None
        got = MediaLive()
        _check(self._call(self._lib.sc_media_live_get, ctypes.byref(got)))
        return {
            "live": bool(got.live), "fps": round(got.fps, 1), "pictures": int(got.pictures), "shown": int(got.shown),
            "since_picture_ms": round(got.since_picture_ms, 1), "sound": bool(got.sound),
            "sound_waiting_ms": round(got.sound_waiting_ms, 1), "cushion_ms": round(got.cushion_ms, 1),
            "sound_ran_dry": int(got.sound_ran_dry),
            "sound_behind_ms": round(got.sound_behind_ms, 1) if got.sync_measured else None,
        }

    def cpu_seconds(self) -> float:
        """CPU seconds its reading and decoding thread has used since it opened (next-level item 15)."""
        got = ctypes.c_double(0.0)
        _check(self._call(self._lib.sc_media_cpu_seconds, ctypes.byref(got)))
        return float(got.value)

    def video_frame(self):
        """The picture on screen now, if it isn't the one this took last: (array, channel order), with the order as the compositors
        take it ("I420/709/tv", "I420A/601/pc", "RGBA"). "blank" when nothing should show from now on. None when
        nothing new is due."""
        import numpy as np

        picture = self._picture
        for _ in range(2):
            out = np.empty(max(1, self._capacity), dtype=np.uint8)
            got = self._call(self._lib.sc_media_video_frame, ctypes.byref(self._seen), ctypes.byref(picture),
                             out.ctypes.data, self._capacity)
            if got == MEDIA_TOO_SMALL:
                self._capacity = int(picture.bytes)
                continue
            if got == MEDIA_BLANK:
                return "blank"
            if got != MEDIA_PICTURE:
                if got < 0:
                    _check(got)
                return None
            self._capacity = int(picture.bytes)  # the next one is most likely this size
            kind = _FORMAT_NAMES.get(picture.format, "RGBA")
            if kind.startswith("I420"):
                pixels = out[:picture.bytes].reshape(picture.height, picture.width)
                matrix = picture.matrix if picture.matrix in (601, 709, 2020) else 601
                return pixels, f"{kind}/{matrix}/{'pc' if picture.full_range else 'tv'}"
            return out[:picture.bytes].reshape(picture.height, picture.width, 4), kind
        return None

    def read_audio(self, count: int, asleep: bool = False):
        """The next `count` stereo samples due (float32, shape (count, 2)); silence where there is none."""
        import numpy as np

        out = np.zeros((count, 2), dtype=np.float32)
        try:
            self._call(self._lib.sc_media_read_audio, out.ctypes.data, count, int(asleep))
        except NativeError:  # closed while the mixer was reading: silence
            pass
        return out

    def debug_fault(self, kind: int) -> None:
        """A crash gate check (tests only): the decoder thread faults at its next step."""
        self._call(self._lib.sc_media_debug_fault, kind)

    def before_close(self, fn) -> None:
        """Call fn() just before the player is freed (the engine's sound mixer stops reading it first)."""
        self._closers = [*getattr(self, "_closers", ()), fn]

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, ctypes.c_void_p()
        if handle:
            for fn in getattr(self, "_closers", ()):
                try:
                    fn()
                except Exception:  # noqa: BLE001 (the mixer is gone already: nothing reads the player)
                    log.exception("native media: letting the sound mixer go of a player failed")
            self._closers = []
            self._lib.sc_media_destroy(handle)
            drain_log()

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (interpreter shutting down)
            pass


class Writer:
    """A recording or stream written by a thread of the engine's own (include/sprigcore.h sc_writer): pictures
    (NV12) and sound (48 kHz stereo floats) are queued, and the writer thread encodes, muxes and writes them with
    SprigCast's FFmpeg, never holding Python's lock. Every method is safe from any thread and returns at once
    except :meth:`wait`."""

    def __init__(self, target: str, video_codec: str, width: int, height: int, fps: tuple[int, int] | int = 30,
                 video_kbps: int = 6000, keyframe_frames: int = 60, video_options: dict[str, str] | None = None,
                 audio_tracks: int = 1, audio_kbps: int = 160, container: str | None = None, queue_frames: int = 8,
                 container_options: dict[str, str] | None = None, track_titles: list[str] | None = None,
                 b_frames: int = 0, device: int | None = None, packets: bool = False):
        """packets: encode only (sc_writer_config.packets): ``target`` gets a small NUT file with the streams,
        finished once the writer runs (open it for codec templates); the packets are taken with take_packet.
        ``device``: the engine's ID3D11Device (Engine.device()) for a hardware encoder (h264_nvenc, ...) that
        takes the engine's pictures on the card from a linked share output; pictures from memory go up first."""
        if not media_ready():
            raise NativeError(-2, "the engine's writer isn't available")
        self._lib = _media_lib()
        num, den = (fps, 1) if isinstance(fps, int) else fps
        options = "\n".join(f"{k}={v}" for k, v in (video_options or {}).items())
        muxing = "\n".join(f"{k}={v}" for k, v in (container_options or {}).items())
        titles = "\n".join(t.replace("\n", " ") for t in track_titles or ())
        self._config = WriterConfig(str(target).encode("utf-8"), container.encode() if container else None,
                                    video_codec.encode(), options.encode() if options else None, int(width),
                                    int(height), int(num), int(den), int(video_kbps), int(keyframe_frames),
                                    int(audio_tracks), int(audio_kbps), int(queue_frames),
                                    muxing.encode() if muxing else None, titles.encode() if titles else None,
                                    max(0, min(4, int(b_frames))), device or None, 1 if packets else 0)
        handle = ctypes.c_void_p()
        _check(self._lib.sc_writer_open(ctypes.byref(self._config), ctypes.byref(handle)))
        self._handle = handle
        self._lock = __import__("threading").Lock()
        self.width, self.height, self.tracks = int(width), int(height), int(audio_tracks)
        self.on_card = bool(device)
        self.packets = bool(packets)
        self._packet = WriterPacket()
        self._buffer = (ctypes.c_uint8 * (1 << 20))()

    def _call(self, fn, *args) -> int:
        with self._lock:
            if not self._handle:
                raise NativeError(-1, "the writer is closed")
            return fn(self._handle, *args)

    def video(self, nv12, pts: int, stride: int | None = None) -> int:
        """Queue one NV12 picture (Y rows, then CbCr rows) at ``pts`` (in frames). SC_OK, WRITER_DROPPED (the queue
        was full) or WRITER_REFUSED (finished or failed)."""
        import numpy as np

        data = np.ascontiguousarray(np.frombuffer(nv12, np.uint8) if not isinstance(nv12, np.ndarray) else nv12)
        stride = stride or self.width
        if data.nbytes < stride * self.height * 3 // 2:
            raise NativeError(-1, "the picture is smaller than the writer's size")
        code = self._call(self._lib.sc_writer_video, data.ctypes.data, int(stride), int(pts))
        if code < 0:
            _check(code)
        return code

    def video_span(self, nv12, first: int, last: int, stride: int | None = None) -> int:
        """Queue one NV12 picture for frames first .. last (a hole filled with it): one place in the queue."""
        import numpy as np

        data = np.ascontiguousarray(np.frombuffer(nv12, np.uint8) if not isinstance(nv12, np.ndarray) else nv12)
        stride = stride or self.width
        if data.nbytes < stride * self.height * 3 // 2:
            raise NativeError(-1, "the picture is smaller than the writer's size")
        code = self._call(self._lib.sc_writer_video_span, data.ctypes.data, int(stride), int(first), int(last))
        if code < 0:
            _check(code)
        return code

    def handle_value(self) -> int:
        """The sc_writer pointer, for linking an engine output to it (Engine.link_output)."""
        with self._lock:
            if not self._handle:
                raise NativeError(-1, "the writer is closed")
            return self._handle.value

    def take_packet(self):
        """Packets mode: the oldest encoded packet as (track, keyframe, pts, dts, (tb_num, tb_den), bytes), track 0
        the video and 1.. the sound; None when none is waiting."""
        info = self._packet
        while True:
            code = self._call(self._lib.sc_writer_packet_take, ctypes.byref(info), self._buffer, len(self._buffer))
            if code == 1:
                return (info.track, bool(info.keyframe), info.pts, info.dts, (info.tb_num, info.tb_den),
                        ctypes.string_at(self._buffer, info.size))
            if code == 0:
                return None
            if code == -1 and info.size > len(self._buffer):  # SC_ERR_ARGUMENT: no room
                self._buffer = (ctypes.c_uint8 * (info.size * 2))()  # a big keyframe: room for it, then again
                continue
            _check(code)

    def set_bitrate(self, kbps: int, max_kbps: int = 0, buffer_kbits: int = 0) -> None:
        """The video bitrate from the next picture on (a stream steering itself)."""
        _check(self._call(self._lib.sc_writer_set_bitrate, int(kbps), int(max_kbps or 0), int(buffer_kbits or 0)))

    def keyframe(self) -> None:
        """The next picture is a keyframe."""
        _check(self._call(self._lib.sc_writer_keyframe))

    def fix_keyframes(self) -> bool:
        """Keyframes only at the regular ones from now on, whoever asks for one (sc_writer_keys_fixed). False when
        this engine is too old to be told."""
        fn = getattr(self._lib, "sc_writer_keys_fixed", None)  # added after interface 59
        if fn is None:
            return False
        if not getattr(fn, "_sc_typed", False):
            fn.restype, fn.argtypes, fn._sc_typed = ctypes.c_int, [ctypes.c_void_p, ctypes.c_int], True
        _check(self._call(fn, 1))
        return True

    def sound_from(self, samples: int) -> bool:
        """Sound handed over from now on begins `samples` into the picture (sc_writer_sound_from). False when this
        engine is too old to be told."""
        fn = getattr(self._lib, "sc_writer_sound_from", None)  # added after interface 59
        if fn is None:
            return False
        if not getattr(fn, "_sc_typed", False):
            fn.restype, fn.argtypes, fn._sc_typed = ctypes.c_int, [ctypes.c_void_p, ctypes.c_int64], True
        _check(self._call(fn, int(samples)))
        return True

    def switch_encoder(self, codec: str, options: dict[str, str] | None = None) -> bool:
        """Swap the video encoder mid-stream (N16): the new one opens beside the old, takes over at its first
        keyframe and nothing drops; if it won't open, the old one carries on. False when this engine is too old to
        switch or ``codec`` isn't an encoder of the same kind; raises when the writer refuses."""
        fn = getattr(self._lib, "sc_writer_switch_encoder", None)  # added after interface 53
        if fn is None:
            return False
        if not getattr(fn, "_sc_typed", False):
            fn.restype = ctypes.c_int
            fn.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
            fn._sc_typed = True
        text = "\n".join(f"{k}={v}" for k, v in (options or {}).items())  # as video_options at the start
        code = self._call(fn, codec.encode("utf-8"), text.encode("utf-8"))
        if code == -1:  # SC_ERR_ARGUMENT: no such encoder, or it makes another codec
            return False
        _check(code)
        return True

    def move_device(self, device: int | None) -> bool:
        """The video encoder goes on on another device of the same card, in the same file (sc_writer_move_device):
        it opens there beside the running one and takes over at a picture from memory. False when this engine is too
        old for it or the writer can't now."""
        fn = getattr(self._lib, "sc_writer_move_device", None)  # added after interface 59
        if fn is None:
            return False
        if not getattr(fn, "_sc_typed", False):
            fn.restype, fn.argtypes, fn._sc_typed = ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p], True
        code = self._call(fn, device or None)
        if code == -1:  # SC_ERR_ARGUMENT
            return False
        _check(code)
        return True

    def to_card(self, device: int) -> bool:
        """The video encoder goes back on the card, on the engine's new device (sc_writer_to_card): beside the one in
        use, no picture waits. stats().on_card says when it's there. False when this engine is too old for it or the
        writer can't now."""
        fn = getattr(self._lib, "sc_writer_to_card", None)  # added after interface 59
        if fn is None:
            return False
        if not getattr(fn, "_sc_typed", False):
            fn.restype, fn.argtypes, fn._sc_typed = ctypes.c_int, [ctypes.c_void_p, ctypes.c_void_p], True
        code = self._call(fn, device)
        if code == -1:  # SC_ERR_ARGUMENT
            return False
        _check(code)
        return True

    def left_card(self) -> int:
        """How many times its encoder went on from memory because the engine let go of its device (0 on an engine too
        old to say)."""
        fn = getattr(self._lib, "sc_writer_left_card", None)  # added after interface 59
        if fn is None:
            return 0
        if not getattr(fn, "_sc_typed", False):
            fn.restype, fn.argtypes, fn._sc_typed = ctypes.c_int, [ctypes.c_void_p], True
        return max(0, int(self._call(fn)))

    def captions(self, pairs: bytes) -> bool:
        """CEA-608 byte pairs (output/cc608.py) for the next pictures, one pair a picture. False when too many
        already wait (they're dropped, never held up)."""
        if len(pairs) % 2:
            raise ValueError("captions come in byte pairs")
        code = self._call(self._lib.sc_writer_captions, bytes(pairs), len(pairs) // 2)
        return code == 0

    def audio(self, block, track: int = 0) -> int:
        """Queue sound for ``track``: (n, 2) float32, 48 kHz, following the last block."""
        import numpy as np

        data = np.ascontiguousarray(block, dtype=np.float32).reshape(-1, 2)
        code = self._call(self._lib.sc_writer_audio, int(track), data.ctypes.data, int(data.shape[0]))
        if code < 0:
            _check(code)
        return code

    def finish(self) -> None:
        """Write what is queued, end the encoders and close the file (on the writer's thread)."""
        _check(self._call(self._lib.sc_writer_finish))

    def wait(self, timeout: float) -> bool:
        """True once the writer's thread is done (finished or failed)."""
        code = self._call(self._lib.sc_writer_wait, int(max(0.0, timeout) * 1000))
        if code < 0:
            _check(code)
        return code == 1

    def stats(self) -> WriterStats:
        out = WriterStats()
        _check(self._call(self._lib.sc_writer_stats_get, ctypes.byref(out)))
        return out

    def link(self, url: str, kbps: int, delay_s: float = 0.0, container: str | None = None,
             max_backlog_s: float = 0.0, resume_backlog_s: float = 0.0, connect_timeout_s: float = 0.0,
             send_timeout_s: float = 0.0, behind_s: float = 0.0, place: str = "") -> "StreamLinkSender":
        """A connection the engine sends this writer's packets to itself (packets mode; sc_link_open). ``place``: the
        place's own address when ``url`` is a bridge on this computer, so the log can name it."""
        config = LinkConfig(str(url).encode("utf-8"), container.encode() if container else None, int(kbps),
                            float(delay_s), float(max_backlog_s), float(resume_backlog_s),
                            int(connect_timeout_s * 1000), int(send_timeout_s * 1000), float(behind_s),
                            str(place).encode("utf-8") if place else None)
        handle = ctypes.c_void_p()
        _check(self._call(self._lib.sc_link_open, ctypes.byref(config), ctypes.byref(handle)))
        return StreamLinkSender(self._lib, handle)

    def file(self, path, container: str | None = None, container_options: dict[str, str] | None = None,
             tracks: tuple[int, ...] = (0,), split_seconds: float = 0.0, split_bytes: int = 0) -> "PacketFileWriter":
        """A recording the engine writes itself from this writer's packets (packets mode; sc_file_open), from
        the next keyframe. ``tracks``: the sound tracks kept (0 = the first)."""
        muxing = "\n".join(f"{k}={v}" for k, v in (container_options or {}).items())
        mask = 0
        for t in tracks:
            mask |= 1 << int(t)
        config = FileConfig(str(path).encode("utf-8"), container.encode() if container else None,
                            muxing.encode() if muxing else None, mask, float(split_seconds), int(split_bytes))
        handle = ctypes.c_void_p()
        _check(self._call(self._lib.sc_file_open, ctypes.byref(config), ctypes.byref(handle)))
        return PacketFileWriter(self._lib, handle)

    def keep(self, seconds: float, spool_path=None) -> None:
        """Keep the last ``seconds`` of packets for clips in the engine (0 = none; sc_writer_keep). spool_path: a
        file of the writer's own for their bytes (removed when it closes); without one they stay in memory."""
        _check(self._call(self._lib.sc_writer_keep, float(seconds),
                          str(spool_path).encode("utf-8") if spool_path else None))

    def kept(self) -> tuple[float, int]:
        """(seconds of video kept for clips, packets kept)."""
        seconds, packets = ctypes.c_double(), ctypes.c_int()
        _check(self._call(self._lib.sc_writer_kept, ctypes.byref(seconds), ctypes.byref(packets)))
        return seconds.value, packets.value

    def hand_out(self, on: bool) -> None:
        """False: packets are no longer queued for take_packet (the engine sends, writes and keeps them)."""
        _check(self._call(self._lib.sc_writer_hand_out, 1 if on else 0))

    def clip_snapshot(self) -> "ClipSnapshot":
        """What a clip saved now would hold (no bytes read or copied); write() makes the file, on any thread.
        Raises NativeError when nothing is kept yet."""
        handle = ctypes.c_void_p()
        _check(self._call(self._lib.sc_clip_snapshot, ctypes.byref(handle)))
        return ClipSnapshot(self._lib, handle)

    def close(self) -> None:
        """Give up whatever is still unwritten and free the writer (finish() and wait() first to keep it)."""
        with self._lock:
            handle, self._handle = self._handle, None
        if handle:
            self._lib.sc_writer_destroy(handle)
            drain_log()

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (interpreter shutting down)
            pass


class EnhancedSender:
    """Twitch Enhanced Broadcasting's connection, packed and sent by a thread of the engine's own (include/
    sprigcore.h sc_esend): ``writers`` are the qualities' packets-mode writers in order (their codec headers are
    copied), ``audio_header`` the AAC encoder's. :meth:`packet` queues one packet and returns at once; stream
    0.. are the qualities, the last one the sound. Every method is safe from any thread."""

    def __init__(self, url: str, writers, audio_header: bytes, audio_kbps: int, audio_rate: int = 48000,
                 channels: int = 2, connect_timeout_s: float = 0.0, send_timeout_s: float = 0.0):
        import contextlib
        import threading

        self._lib = _media_lib()
        if self._lib is None or not hasattr(self._lib, "sc_esend_open"):
            raise NativeError(-2, "the engine can't send Enhanced Broadcasting")
        self._lock = threading.Lock()
        self._handle = None
        self.streams = len(writers) + 1
        handles = (ctypes.c_void_p * len(writers))()
        with contextlib.ExitStack() as held:  # no writer closes while its headers are read
            for i, writer in enumerate(writers):
                held.enter_context(writer._lock)
                if not writer._handle:
                    raise NativeError(-1, "a quality's writer is closed")
                handles[i] = writer._handle
            config = EsendConfig(str(url).encode("utf-8"), handles, len(writers), bytes(audio_header),
                                 len(audio_header), int(audio_rate), int(channels), int(audio_kbps),
                                 int(connect_timeout_s * 1000), int(send_timeout_s * 1000))
            handle = ctypes.c_void_p()
            _check(self._lib.sc_esend_open(ctypes.byref(config), ctypes.byref(handle)))
        self._handle = handle

    def packet(self, stream: int, data: bytes, pts: int, dts: int, time_base, key: bool) -> bool:
        """Queue one packet (copied). False once the connection failed, finished or is closed."""
        with self._lock:
            if not self._handle:
                return False
            code = self._lib.sc_esend_packet(self._handle, int(stream), data, len(data), int(pts), int(dts),
                                             int(time_base.numerator), int(time_base.denominator), 1 if key else 0)
        if code == WRITER_REFUSED:
            return False
        _check(code)
        return True

    def stats(self) -> EsendStats:
        out = EsendStats()
        with self._lock:
            if not self._handle:
                out.state = LINK_STATES.index("failed")
                return out
            _check(self._lib.sc_esend_stats_get(self._handle, ctypes.byref(out)))
        return out

    def finish(self) -> None:
        """Take nothing new, send what waits, then end the stream properly."""
        with self._lock:
            if self._handle:
                _check(self._lib.sc_esend_finish(self._handle))

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
        if handle:
            self._lib.sc_esend_destroy(handle)
            drain_log()

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (interpreter shutting down)
            pass


class StreamLinkSender:
    """One connection of a packets-mode writer, sent by a thread of the engine's own (include/sprigcore.h sc_link).
    It outlives its writer safely (it then says "failed"). Every method is safe from any thread."""

    def __init__(self, lib, handle: ctypes.c_void_p):
        self._lib, self._handle = lib, handle
        self._lock = __import__("threading").Lock()

    def stats(self) -> LinkStats:
        out = LinkStats()
        with self._lock:
            if not self._handle:
                out.state = LINK_STATES.index("failed")
                return out
            _check(self._lib.sc_link_stats_get(self._handle, ctypes.byref(out)))
        return out

    def finish(self) -> None:
        """Take nothing new, send what waits (a stream delay's packets at their times), then close properly."""
        with self._lock:
            if self._handle:
                _check(self._lib.sc_link_finish(self._handle))

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
        if handle:
            self._lib.sc_link_destroy(handle)
            drain_log()

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (interpreter shutting down)
            pass


class ClipSnapshot:
    """A clip taken from a writer's kept packets (include/sprigcore.h sc_clip), to be written once."""

    def __init__(self, lib, handle: ctypes.c_void_p):
        self._lib, self._handle = lib, handle
        self._lock = __import__("threading").Lock()

    def write(self, path, container: str | None = None, container_options: dict[str, str] | None = None,
              tracks: tuple[int, ...] = (0,)) -> None:
        """Writes the clip on this thread (Python's lock is free meanwhile). Raises NativeError if it couldn't
        be written, or its start has been recorded over since."""
        muxing = "\n".join(f"{k}={v}" for k, v in (container_options or {}).items())
        mask = 0
        for t in tracks:
            mask |= 1 << int(t)
        with self._lock:
            if not self._handle:
                raise NativeError(-1, "the clip is closed")
            _check(self._lib.sc_clip_write(self._handle, str(path).encode("utf-8"),
                                           container.encode() if container else None,
                                           muxing.encode() if muxing else None, mask))

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
        if handle:
            self._lib.sc_clip_destroy(handle)

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (interpreter shutting down)
            pass


class PacketFileWriter:
    """A recording written by a thread of the engine's own from a packets-mode writer's packets
    (include/sprigcore.h sc_file). It outlives its writer safely. Every method is safe from any thread."""

    def __init__(self, lib, handle: ctypes.c_void_p):
        self._lib, self._handle = lib, handle
        self._lock = __import__("threading").Lock()
        self._last = FileStats()
        self._last.state = FILE_STATES.index("finished")
        self._parts: list[tuple[str, float, list[dict]]] = []

    def _do(self, fn, *args) -> int:
        with self._lock:
            if not self._handle:
                return 0
            code = fn(self._handle, *args)
        if code < 0:
            _check(code)
        return code

    def pause(self) -> bool:
        return self._do(self._lib.sc_file_pause) == 1

    def resume(self) -> bool:
        return self._do(self._lib.sc_file_resume) == 1

    def chapter(self, name: str) -> float | None:
        """Marks a chapter at the newest picture written; its seconds into the part, or None when nothing is
        being written."""
        at = ctypes.c_double()
        done = self._do(self._lib.sc_file_chapter, str(name).encode("utf-8"), ctypes.byref(at))
        return at.value if done == 1 else None

    def finish(self) -> None:
        """End the file just before the next keyframe (asked for now); stats().state_name turns "finished"."""
        self._do(self._lib.sc_file_finish)

    def stats(self) -> FileStats:
        with self._lock:
            if self._handle:
                out = FileStats()
                _check(self._lib.sc_file_stats_get(self._handle, ctypes.byref(out)))
                self._last = out
            return self._last

    def parts(self) -> list[tuple[str, float, list[dict]]]:
        """Every file started so far: (path, seconds, chapters as output/replay.py chapter_list gives them). A
        part's seconds and chapters are filled once it's finished."""
        from fractions import Fraction

        with self._lock:
            if not self._handle:
                return list(self._parts)
            out = []
            path, title = ctypes.create_string_buffer(4096), ctypes.create_string_buffer(1024)
            seconds, count = ctypes.c_double(), ctypes.c_int()
            start, end = ctypes.c_int64(), ctypes.c_int64()
            index = 0
            while self._lib.sc_file_part(self._handle, index, path, len(path), ctypes.byref(seconds),
                                         ctypes.byref(count)) == SC_OK:
                chapters = []
                for c in range(count.value):
                    if self._lib.sc_file_part_chapter(self._handle, index, c, ctypes.byref(start), ctypes.byref(end),
                                                      title, len(title)) != SC_OK:
                        break
                    chapters.append({"id": c + 1, "start": start.value, "end": end.value,
                                     "time_base": Fraction(1, 1000),
                                     "metadata": {"title": title.value.decode("utf-8", "replace")}})
                out.append((path.value.decode("utf-8", "replace"), seconds.value, chapters))
                index += 1
            self._parts = out
            return list(out)

    def close(self) -> None:
        """Close what there is at once (finish() first, and wait for "finished", to end it at a keyframe)."""
        with self._lock:
            handle = self._handle
        if handle:
            self._lib.sc_file_stop(handle)  # closed (or given 10 s): its last numbers and parts are kept
            self.stats()
            self.parts()
        with self._lock:
            handle, self._handle = self._handle, None
        if handle:
            self._lib.sc_file_destroy(handle)
            drain_log()

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (interpreter shutting down)
            pass


class SoundCapture:
    """A microphone or desktop sound the engine reads itself (include/sprigcore.h sc_capture): WASAPI on a thread of
    its own, pushed straight into one sound of a SoundMixer. Made by SoundMixer.capture; closed before the mixer."""

    def __init__(self, lib, handle: ctypes.c_void_p, mixer: SoundMixer):
        self._lib, self._handle, self._mixer = lib, handle, mixer
        self._stats = CaptureStats()
        self._pauses = 0  # how many have been told (pause)
        self._lock = __import__("threading").Lock()

    def stats(self) -> dict:
        """{"state": "capturing" ..., "device", "error", "frames", "gaps", "channels", "rate"}."""
        with self._lock:
            if not self._handle:
                return {"state": "closed", "device": "", "error": "", "frames": 0, "gaps": 0, "channels": 0,
                        "rate": 0}
            _check(self._lib.sc_capture_stats_get(self._handle, ctypes.byref(self._stats)))
            st = self._stats
            state = CAPTURE_STATES[st.state] if 0 <= st.state < len(CAPTURE_STATES) else "failed"
            return {"state": state, "device": st.device, "error": st.error.decode("utf-8", "replace"),
                    "frames": int(st.frames), "gaps": int(st.gaps), "channels": st.channels, "rate": st.rate}

    def pause(self) -> tuple[int, float, float, float] | None:
        """(how many times since last asked its device gave nothing for a second or more, and of the last time: its
        length, the longest the engine went without looking, what was recorded meanwhile and never came), in seconds, -1 where not
        known. None on an engine that can't say."""
        with self._lock:
            if not self._handle or not hasattr(self._lib, "sc_capture_pause"):
                return None
            seconds, late, lost = ctypes.c_double(), ctypes.c_double(), ctypes.c_double()
            count = self._lib.sc_capture_pause(self._handle, ctypes.byref(seconds), ctypes.byref(late),
                                               ctypes.byref(lost))
            new, self._pauses = int(count) - self._pauses, int(count)
            return new, seconds.value, late.value, lost.value

    def set_apps(self, pids) -> None:
        """APPS: which apps (process ids; each with what it started) from now on. The engine opens and closes them on
        its own thread."""
        pids = [int(p) for p in pids]
        with self._lock:
            if not self._handle:
                return
            array = (ctypes.c_uint32 * max(1, len(pids)))(*pids)
            _check(self._lib.sc_capture_set_apps(self._handle, array, len(pids)))

    def direct(self, playback: SoundPlayback | None, gain: float = 1.0) -> None:
        """Low delay: this capture's sound also goes straight to `playback` (open_direct_playback) at `gain`, not
        through the mix (an instrument heard as it's played). None: no longer."""
        with self._lock:
            if not self._handle:
                return
            was = self.__dict__.get("_direct")
            target = playback._handle if playback is not None else None
            if playback is not None and not target:
                target, playback = None, None
            _check(self._lib.sc_capture_direct(self._handle, target, float(gain)))
            self._direct = playback
        if was is not None and was is not playback:
            was._feeders.discard(self)
        if playback is not None:
            playback._feeders.add(self)

    def close(self) -> None:
        if self.__dict__.get("_direct") is not None:
            self.direct(None)
        with self._lock:
            handle, self._handle = self._handle, None
        if handle:
            self._close_handle(handle)
        mixer = self._mixer
        if mixer is not None:
            captures = mixer.__dict__.get("_captures", [])
            if self in captures:
                captures.remove(self)

    def _close_handle(self, handle) -> None:
        self._lib.sc_capture_close(handle)  # joins its thread: no push after this

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (never from a destructor)
            pass


class SoundPlayback(SoundCapture):
    """One of a SoundMixer's mixes played on a playback device by the engine (include/sprigcore.h sc_playback):
    WASAPI on a thread of its own. Made by SoundMixer.play; closed before the mixer."""

    def __init__(self, lib, handle: ctypes.c_void_p, mixer: SoundMixer | None):
        super().__init__(lib, handle, mixer)
        self._stats = PlaybackStats()
        self._feeders: set = set()  # captures handing it their sound (low delay): let go of before it closes

    def stats(self) -> dict:
        """{"state": "playing" ..., "device", "error", "frames", "underruns", "dropped", "channels", "rate"}."""
        with self._lock:
            if not self._handle:
                return {"state": "closed", "device": "", "error": "", "frames": 0, "underruns": 0, "dropped": 0,
                        "channels": 0, "rate": 0}
            _check(self._lib.sc_playback_stats_get(self._handle, ctypes.byref(self._stats)))
            st = self._stats
            state = CAPTURE_STATES[st.state] if 0 <= st.state < len(CAPTURE_STATES) else "failed"
            return {"state": "playing" if state == "capturing" else state, "device": st.device,
                    "error": st.error.decode("utf-8", "replace"), "frames": int(st.frames),
                    "underruns": int(st.underruns), "dropped": int(st.dropped), "channels": st.channels,
                    "rate": st.rate}

    def _close_handle(self, handle) -> None:
        for feeder in list(self._feeders):
            feeder.direct(None)  # no capture hands sound to a closed playback
        self._lib.sc_playback_close(handle)  # joins its thread and removes its tap


def open_direct_playback(device: str = "") -> SoundPlayback:
    """Low delay (an instrument heard as it's played): a playback fed straight by captures (SoundCapture.direct),
    no mix, at most 20 ms waiting. Close it yourself (it lets go of its captures first)."""
    lib = _media_lib()
    if lib is None:
        raise NativeError(-5, "the native engine isn't available")
    out = ctypes.c_void_p()
    _check(lib.sc_playback_open_direct(device or "", ctypes.byref(out)))
    return SoundPlayback(lib, out, None)


def _wide_text(call) -> str:
    """A call that writes text into a buffer and returns the length it needed (or a negative error)."""
    size = 1024
    while True:
        buf = ctypes.create_unicode_buffer(size)
        need = call(buf, size)
        if need < 0:
            _check(need)
        if need < size:
            return buf.value
        size = need + 1


def asio_drivers() -> list[str]:
    """Installed ASIO drivers by name (Windows; none elsewhere or without the engine). Nothing is loaded."""
    lib = _media_lib()
    if lib is None:
        return []
    return [line for line in _wide_text(lib.sc_asio_drivers).split("\n") if line]


def asio_channels(driver: str) -> tuple[list[str], list[str]]:
    """An ASIO driver's (input names, output names). It's opened for a moment when nothing uses it, so another
    app holding the interface makes this raise NativeError."""
    lib = _media_lib()
    if lib is None:
        raise NativeError(-5, "the native engine isn't available")
    ins: list[str] = []
    outs: list[str] = []
    for line in _wide_text(lambda buf, size: lib.sc_asio_channels(driver, buf, size)).split("\n"):
        kind, _, name = line.partition("\t")
        (ins if kind == "in" else outs if kind == "out" else []).append(name)
    return ins, outs


class SoundVisual:
    """An audio visualizer drawn by the engine (include/sprigcore.h sc_visual, store/audio_visualizer.py's look):
    a thread of its own hears one of a mixer's sounds and draws it at most 30 times a second, and the engine's frame
    thread takes the drawings itself (Engine.attach_media). Made by SoundMixer.visual (closed before the mixer), or
    with no mixer for checks (then it hears only :meth:`push`, and draws only on :meth:`step` unless clocked)."""

    def __init__(self, mixer: SoundMixer | None = None, what: int = -1, clocked: bool = True, lib=None):
        lib = lib or (mixer._lib if mixer is not None else _media_lib())
        if lib is None:
            raise NativeError(-5, "the native engine isn't available")
        self._lib, self._mixer = lib, mixer
        self._lock = __import__("threading").Lock()
        handle = ctypes.c_void_p()
        _check(lib.sc_visual_open(mixer._handle if mixer is not None else None, int(what), int(bool(clocked)),
                                  ctypes.byref(handle)))
        self._handle = handle
        self._seen = ctypes.c_uint64(0)
        self.what = int(what)

    def _call(self, fn) -> int:
        with self._lock:
            if not self._handle:
                raise NativeError(-1, "the visualizer is closed")
            return fn(self._handle)

    def listen(self, what: int) -> None:
        """Hear another of the mixer's sounds (a track, or MIXER_SOURCE_TAP + a sound; < 0: nothing)."""
        if what != self.what:
            _check(self._call(lambda h: self._lib.sc_visual_listen(h, int(what))))
            self.what = int(what)

    def set_look(self, style: str, bars: int, smoothing: float, sensitivity: float, mirror: bool,
                 color: tuple, peak: tuple) -> None:
        look = VisualLook(VISUAL_STYLES.index(style) if style in VISUAL_STYLES else 0, int(bars), float(smoothing),
                          float(sensitivity), int(bool(mirror)), (ctypes.c_double * 4)(*color),
                          (ctypes.c_double * 4)(*peak))
        _check(self._call(lambda h: self._lib.sc_visual_set_look(h, ctypes.byref(look))))

    def push(self, block) -> None:
        import numpy as np

        data = np.ascontiguousarray(block, dtype=np.float32)
        _check(self._call(lambda h: self._lib.sc_visual_push(h, data.ctypes.data, int(data.shape[0]))))

    def step(self, dt: float) -> bool:
        got = self._call(lambda h: self._lib.sc_visual_step(h, float(dt)))
        _check(min(got, 0))
        return got == 1

    def values(self):
        import numpy as np

        bands, wave = np.zeros(128, np.float32), np.zeros(256, np.float32)
        got = self._call(lambda h: self._lib.sc_visual_values(h, bands.ctypes.data, 128, wave.ctypes.data, 256))
        _check(min(got, 0))
        return bands[:got].copy(), wave

    def draw(self, bands, wave):
        import numpy as np

        b = np.ascontiguousarray(bands, dtype=np.float32)
        w = np.ascontiguousarray(wave, dtype=np.float32)
        out = np.empty((VISUAL_SIZE[1], VISUAL_SIZE[0], 4), np.uint8)
        _check(self._call(lambda h: self._lib.sc_visual_draw(h, b.ctypes.data, len(b), w.ctypes.data, len(w),
                                                               out.ctypes.data)))
        return out

    def frame(self, out) -> bool:
        """Copies its newest drawing into out ((400, 1280, 4) uint8, pBGRA) if there is a new one."""
        got = self._call(lambda h: self._lib.sc_visual_frame(h, ctypes.byref(self._seen), out.ctypes.data))
        _check(min(got, 0))
        return got == 1

    @property
    def closed(self) -> bool:
        return not self._handle

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, None
        if handle:
            self._lib.sc_visual_close(handle)  # joins its thread and removes its tap
        mixer = self._mixer
        if mixer is not None:
            captures = mixer.__dict__.get("_captures", [])
            if self in captures:
                captures.remove(self)

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (never from a destructor)
            pass


def _later(lib, name: str, args: list):
    """A function added after the interface number was last raised, or None in an older library."""
    fn = getattr(lib, name, None)
    if fn is not None and fn.argtypes is None:
        fn.argtypes, fn.restype = args, ctypes.c_int
    return fn


class SoundMixer:
    """The engine's sound mixer (include/sprigcore.h sc_mixer): one 48 kHz stereo mix of every sound, mixed on a
    thread of the engine's own (clocked) so it never waits on Python. audio/native_mixer.py drives it like
    audio/native_mixer.py's NativeMixer. Every method is safe from any thread."""

    def __init__(self, clocked: bool = True):
        lib = _media_lib()
        if lib is None:
            raise NativeError(-5, "the native engine isn't available")
        self._lib = lib
        handle = ctypes.c_void_p()
        _check(lib.sc_mixer_create(int(clocked), ctypes.byref(handle)))
        self._handle = handle
        self._lock = __import__("threading").Lock()
        self._level = MixerLevel()

    def _call(self, fn, *args) -> int:
        handle = self._handle
        if not handle:
            raise NativeError(-1, "the mixer is closed")
        return fn(handle, *args)

    @staticmethod
    def _settings(gain=1.0, mono=False, balance=0.0, delay_ms=0, tracks=(), monitor=False, voice=False,
                  bloom_out=False, monitor_db=0.0, duck_keep=False) -> MixerSourceSettings:
        # voice: 1 leads ducking and is never ducked, 2 = left alone (duck_keep: neither leads nor is ducked)
        mask = 0
        for name in tracks:
            if name in MIXER_TRACKS:
                mask |= 1 << MIXER_TRACKS.index(name)
        return MixerSourceSettings(float(gain), int(bool(mono)), float(balance), int(delay_ms), mask,
                                   int(bool(monitor)), 1 if voice else (2 if duck_keep else 0), int(bool(bloom_out)), float(monitor_db))

    def add_source(self, **settings) -> int:
        out = ctypes.c_int()
        _check(self._call(self._lib.sc_mixer_source_add, ctypes.byref(self._settings(**settings)), ctypes.byref(out)))
        return out.value

    def set_source(self, source: int, **settings) -> None:
        _check(self._call(self._lib.sc_mixer_source_set, int(source), ctypes.byref(self._settings(**settings))))

    def remove_source(self, source: int) -> None:
        _check(self._call(self._lib.sc_mixer_source_remove, int(source)))

    def cushion(self, source: int, frames: int) -> None:
        """Keep at least `frames` of a pushed sound queued ahead (up to 16 blocks): Python's sounds ride out a held
        lock instead of running dry."""
        _check(self._call(self._lib.sc_mixer_source_cushion, int(source), int(frames)))

    def push(self, source: int, block) -> None:
        """Samples a sound made: float32 (n, 2) at 48 kHz."""
        import numpy as np

        data = np.ascontiguousarray(block, dtype=np.float32)
        _check(self._call(self._lib.sc_mixer_source_push, int(source), data.ctypes.data, int(data.shape[0])))

    def quiet(self, source: int) -> bool:
        """A pushed sound is silent until its next push: the engine queues the silence itself. False: an older
        engine can't, so go on pushing."""
        fn = _later(self._lib, "sc_mixer_source_quiet", [ctypes.c_void_p, ctypes.c_int])
        if fn is None:
            return False
        _check(self._call(fn, int(source)))
        return True

    def set_filters(self, source: int, filters: list[tuple]) -> None:
        """A sound's built-in filters in order: (FILTER_*, the sound it follows or 0, its numbers), or for
        FILTER_GRAPH (FILTER_GRAPH, 0, its FFmpeg chain as text: a filter a line, "name<TAB>args").
        A voice changer: (FILTER_VOICE, 0, (pitch, formant, original), chain text or ""): semitones, and how much of
        the original is mixed back in, 0 to 1. Keep it in the list with zeros and "" to turn it off without a gap."""
        array = (MixerFilter * max(1, len(filters)))()
        texts = (ctypes.c_char_p * max(1, len(filters)))()
        for i, (kind, follow, numbers, *chain) in enumerate(filters):
            array[i].kind, array[i].follow = int(kind), int(follow)
            if isinstance(numbers, str):
                texts[i] = numbers.encode("utf-8")
                continue
            for k, value in enumerate(list(numbers)[:6]):
                array[i].p[k] = float(value)
            if chain and chain[0]:
                texts[i] = chain[0].encode("utf-8")
        _check(self._call(self._lib.sc_mixer_source_filters_text, int(source), array, texts, len(filters)))

    def filter_latency(self, source: int) -> int:
        """How many samples a sound's filters hold it back by now (48 are a millisecond)."""
        late = ctypes.c_int(0)
        _check(self._call(self._lib.sc_mixer_source_filters_latency, int(source), ctypes.byref(late)))
        return late.value

    def link_media(self, source: int, player: MediaPlayer | None, asleep: bool = False) -> None:
        """The sound reads straight from an engine player (None: pushed again)."""
        if player is None:
            _check(self._call(self._lib.sc_mixer_source_media, int(source), None, 0))
            return
        with player._lock:  # against close(): it swaps the handle under this lock, then unlinks, then frees
            if not player._handle:
                raise NativeError(-1, "the player is closed")
            _check(self._call(self._lib.sc_mixer_source_media, int(source), player._handle, int(bool(asleep))))

    def set_ducking(self, enabled: bool, amount_db: float, threshold_db: float, attack_ms: float,
                    release_ms: float, hold_ms: float) -> None:
        d = MixerDucking(int(bool(enabled)), float(amount_db), float(threshold_db), float(attack_ms),
                         float(release_ms), float(hold_ms))
        _check(self._call(self._lib.sc_mixer_set_ducking, ctypes.byref(d)))

    def set_push(self, source: int, mode: int, release_ms: int) -> None:
        """Push to talk on one sound (PUSH_TALK or PUSH_MUTE; PUSH_OFF or source 0: none)."""
        _check(self._call(self._lib.sc_mixer_push_set, int(source), int(mode), int(release_ms)))

    def push_key(self, down: bool) -> None:
        _check(self._call(self._lib.sc_mixer_push_key, int(bool(down))))

    def add_tap(self, what: list[int]) -> int:
        entries = (ctypes.c_int * len(what))(*what)
        out = ctypes.c_int()
        _check(self._call(self._lib.sc_mixer_tap_add, entries, len(what), ctypes.byref(out)))
        return out.value

    def remove_tap(self, tap: int) -> None:
        _check(self._call(self._lib.sc_mixer_tap_remove, int(tap)))

    def tap_writer(self, tap: int, writer) -> None:
        """A tap's blocks go straight into a Writer's sound on the mixer's thread (None: taken with take() again).
        They wait until tap_go(): first write what take() gave before."""
        if writer is None:
            _check(self._call(self._lib.sc_mixer_tap_writer, int(tap), None))
            return
        with writer._lock:  # not closed under the call
            if not writer._handle:
                raise NativeError(-1, "the writer is closed")
            _check(self._call(self._lib.sc_mixer_tap_writer, int(tap), writer._handle))

    def tap_go(self, tap: int) -> None:
        _check(self._call(self._lib.sc_mixer_tap_go, int(tap)))

    def tap_pause(self, tap: int, paused: bool) -> None:
        _check(self._call(self._lib.sc_mixer_tap_pause, int(tap), int(bool(paused))))

    def take(self, tap: int, entries: int):
        """The oldest waiting block of a tap: (index, float32 array (entries, BLOCK, 2), dropped so far) or None."""
        import numpy as np

        out = np.empty((entries, MIXER_BLOCK, 2), np.float32)
        index, dropped = ctypes.c_int64(), ctypes.c_uint64()
        got = self._call(self._lib.sc_mixer_tap_take, int(tap), out.ctypes.data, out.size, ctypes.byref(index),
                         ctypes.byref(dropped))
        _check(min(got, 0))
        return (index.value, out, dropped.value) if got == 1 else None

    def tick(self, count: int = 1) -> None:
        _check(self._call(self._lib.sc_mixer_tick, int(count)))

    def wait(self, after: int, timeout_ms: int) -> int:
        """Blocks mixed so far, once more than `after` (or the timeout passed). Python's lock is let go meanwhile."""
        now = ctypes.c_int64()
        _check(min(0, self._call(self._lib.sc_mixer_wait, ctypes.c_int64(after), int(timeout_ms), ctypes.byref(now))))
        return now.value

    def levels(self, source: int) -> tuple[float, float, float, int]:
        """(peak dB since last asked, last block's RMS dB, level, underruns); MIXER_MASTER: the stream track,
        with level = the ducking gain."""
        with self._lock:
            _check(self._call(self._lib.sc_mixer_levels, int(source), ctypes.byref(self._level)))
            lv = self._level
            return lv.peak_db, lv.rms_db, lv.level, int(lv.underruns)

    def levels_of(self, sources: list[int]) -> list[tuple[float, float, float, int]]:
        """levels() of each, in one call."""
        fn = _later(self._lib, "sc_mixer_levels_of", [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.c_int,
                                                      ctypes.POINTER(MixerLevel)])
        if fn is None:
            return [self.levels(source) for source in sources]
        n = len(sources)
        out = (MixerLevel * max(1, n))()
        _check(self._call(fn, (ctypes.c_int * max(1, n))(*sources), n, out))
        return [(lv.peak_db, lv.rms_db, lv.level, int(lv.underruns)) for lv in out[:n]]

    def capture(self, source: int, device: str = "", loopback: bool | int = False) -> SoundCapture:
        """Read a microphone or desktop sound (by name; "" = the Windows default) straight into this sound.
        loopback 2 (OTHERS): everything the PC plays but SprigCast's own sound (device ignored); 3 (APPS): the
        sound of the apps set_apps names, added together (device ignored)."""
        with self._lock:
            handle = self._handle
            if not handle:
                raise NativeError(-1, "the mixer is closed")
            out = ctypes.c_void_p()
            _check(self._lib.sc_capture_open(handle, int(source), device or "", int(loopback) if loopback in (OTHERS, APPS) else int(bool(loopback)),
                                             ctypes.byref(out)))
            made = SoundCapture(self._lib, out, self)
            self.__dict__.setdefault("_captures", []).append(made)
            return made

    def play(self, what: int, device: str = "") -> SoundPlayback:
        """Play a mix (MIXER_MONITOR or a track's index) on a playback device (by name; "" = the Windows default)."""
        with self._lock:
            handle = self._handle
            if not handle:
                raise NativeError(-1, "the mixer is closed")
            out = ctypes.c_void_p()
            _check(self._lib.sc_playback_open(handle, int(what), device or "", ctypes.byref(out)))
            made = SoundPlayback(self._lib, out, self)
            self.__dict__.setdefault("_captures", []).append(made)  # closed before the mixer, as captures are
            return made

    def visual(self, what: int) -> SoundVisual:
        """An audio visualizer hearing `what` (a track's index, or MIXER_SOURCE_TAP + a sound; < 0: nothing)."""
        with self._lock:
            if not self._handle:
                raise NativeError(-1, "the mixer is closed")
            made = SoundVisual(self, what)
            self.__dict__.setdefault("_captures", []).append(made)  # closed before the mixer, as captures are
            return made

    def close(self) -> None:
        with self._lock:
            captures, self.__dict__["_captures"] = self.__dict__.get("_captures", []), []
        for c in captures:  # they push into this mixer: they end first
            c.close()
        handle, self._handle = self._handle, None
        if handle:
            self._lib.sc_mixer_destroy(handle)

    def __del__(self):
        try:
            self.close()
        except Exception:  # noqa: BLE001 (never from a destructor)
            pass
