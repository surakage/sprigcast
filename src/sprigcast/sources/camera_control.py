"""A webcam's own pan, tilt and zoom, for the Move plugin's camera moves (Windows, Linux and macOS).

Windows lets an app turn a camera's controls through DirectShow (IAMCameraControl) while another part of the app
reads its picture: the controls belong to the device, not to whoever opened it. Written from Microsoft's public
DirectShow interface descriptions with ctypes, so there's nothing extra to install.

On Linux the same controls are V4L2's (V4L2_CID_PAN/TILT/ZOOM_ABSOLUTE, LinuxCameraControl): the camera's device
opened a second time, which V4L2 allows while SprigCast reads its picture.

On a Mac (MacCameraControl) a plugged-in USB webcam turns through SprigCast's small helper
(packaging/unix/mac_camera_move.m, Contents/MacOS/SprigCastCameraMove), which speaks the USB Video Class's own
controls. A Mac's built-in camera can't turn, but camera moves stay on Macs for the webcams people plug in (user
2026-12-01: judge a Mac by what can be plugged into it, not by what's built in).

Use it from one worker thread (open_camera, then range/get/set, then close on that same thread): the calls can
block for a moment while the camera turns.
"""

from __future__ import annotations

import ctypes
import logging
import os
import struct
import sys
import uuid
from ctypes import POINTER, byref, c_long, c_ulong, c_void_p

log = logging.getLogger(__name__)

PAN, TILT, ROLL, ZOOM, EXPOSURE, IRIS, FOCUS = range(7)  # CameraControlProperty
_MANUAL = 2  # CameraControl_Flags_Manual


class _GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]


def _guid(text: str) -> _GUID:
    g = _GUID()
    ctypes.memmove(byref(g), uuid.UUID(text).bytes_le, 16)
    return g


_CLSID_SYSTEM_DEVICE_ENUM = "62BE5D10-60EB-11d0-BD3B-00A0C911CE86"
_IID_CREATE_DEV_ENUM = "29840822-5B84-11D0-BD3B-00A0C911CE86"
_CLSID_VIDEO_INPUT_CATEGORY = "860BB310-5D01-11d0-BD3B-00A0C911CE86"
_IID_BASE_FILTER = "56A86895-0AD4-11CE-B03A-0020AF0BA770"
_IID_CAMERA_CONTROL = "C6E13370-30AC-11d0-A18C-00A0C9118956"


def _method(ptr: c_void_p, index: int, restype, *argtypes):
    """A COM method by its place in the interface's table (the first argument, the interface, is added)."""
    table = ctypes.cast(ptr, POINTER(POINTER(c_void_p)))[0]
    return ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)(table[index])


def _release(ptr: c_void_p) -> None:
    if ptr and ptr.value:
        try:
            _method(ptr, 2, c_ulong)(ptr)
        except OSError:
            pass


def _plain_path(text: str) -> str:
    """A device path as both DirectShow's names and the camera list spell it, for comparing."""
    text = text.lower().replace("@device:pnp:", "")
    return text.split("#{")[0].lstrip("\\?")


def path_matches(display_name: str, path: str) -> bool:
    if not path:
        return False
    a, b = _plain_path(display_name), _plain_path(path)
    return bool(a) and bool(b) and (a in b or b in a)


class CameraControl:
    """One camera's pan, tilt and zoom (and the other IAMCameraControl properties)."""

    def __init__(self, control: c_void_p, filt: c_void_p):
        self._control, self._filter = control, filt

    def range(self, prop: int) -> tuple[int, int, int, int] | None:
        """(lowest, highest, step, default), or None when this camera can't do it."""
        lo, hi, step, default, caps = c_long(), c_long(), c_long(), c_long(), c_long()
        try:
            _method(self._control, 3, ctypes.HRESULT, c_long, *(POINTER(c_long),) * 5)(
                self._control, prop, byref(lo), byref(hi), byref(step), byref(default), byref(caps))
        except OSError:
            return None
        if hi.value <= lo.value:
            return None
        return lo.value, hi.value, max(1, step.value), default.value

    def get(self, prop: int) -> int | None:
        value, flags = c_long(), c_long()
        try:
            _method(self._control, 5, ctypes.HRESULT, c_long, POINTER(c_long), POINTER(c_long))(
                self._control, prop, byref(value), byref(flags))
        except OSError:
            return None
        return value.value

    def set(self, prop: int, value: int) -> bool:
        try:
            _method(self._control, 4, ctypes.HRESULT, c_long, c_long, c_long)(self._control, prop, int(value), _MANUAL)
        except OSError:
            return False
        return True

    def close(self) -> None:
        _release(self._control)
        _release(self._filter)
        self._control = self._filter = c_void_p()


# Linux: V4L2 controls ------------------------------------------------------------------------------------------

# videodev2.h: struct v4l2_queryctrl is 68 bytes (id, type, name[32], min, max, step, default, flags, reserved[2]),
# struct v4l2_control is 8 (id, value).
_QUERYCTRL = struct.Struct("<II32siiiiI8x")
VIDIOC_QUERYCTRL = (3 << 30) | (_QUERYCTRL.size << 16) | (ord("V") << 8) | 36
VIDIOC_G_CTRL = (3 << 30) | (8 << 16) | (ord("V") << 8) | 27
VIDIOC_S_CTRL = (3 << 30) | (8 << 16) | (ord("V") << 8) | 28
V4L2_CTRL_FLAG_DISABLED = 0x0001
_V4L2_CAMERA = 0x009A0900  # V4L2_CID_CAMERA_CLASS_BASE
V4L2_IDS = {PAN: _V4L2_CAMERA + 8, TILT: _V4L2_CAMERA + 9, ZOOM: _V4L2_CAMERA + 13, FOCUS: _V4L2_CAMERA + 10,
            EXPOSURE: _V4L2_CAMERA + 2, IRIS: _V4L2_CAMERA + 17}  # the *_ABSOLUTE controls


class LinuxCameraControl:
    """One V4L2 camera's pan, tilt and zoom, through its device opened a second time."""

    def __init__(self, fd: int, ioctl=None):
        import fcntl

        self._fd = fd
        self._ioctl = ioctl or fcntl.ioctl

    def range(self, prop: int) -> tuple[int, int, int, int] | None:
        cid = V4L2_IDS.get(prop)
        if cid is None or self._fd < 0:
            return None
        buf = bytearray(_QUERYCTRL.pack(cid, 0, b"", 0, 0, 0, 0, 0))
        try:
            self._ioctl(self._fd, VIDIOC_QUERYCTRL, buf)
        except OSError:
            return None  # this camera can't do it
        _id, _kind, _name, lo, hi, step, default, flags = _QUERYCTRL.unpack(bytes(buf))
        if flags & V4L2_CTRL_FLAG_DISABLED or hi <= lo:
            return None
        return lo, hi, max(1, step), default

    def get(self, prop: int) -> int | None:
        cid = V4L2_IDS.get(prop)
        if cid is None or self._fd < 0:
            return None
        buf = bytearray(struct.pack("<Ii", cid, 0))
        try:
            self._ioctl(self._fd, VIDIOC_G_CTRL, buf)
        except OSError:
            return None
        return struct.unpack("<Ii", bytes(buf))[1]

    def set(self, prop: int, value: int) -> bool:
        cid = V4L2_IDS.get(prop)
        if cid is None or self._fd < 0:
            return False
        try:
            self._ioctl(self._fd, VIDIOC_S_CTRL, bytearray(struct.pack("<Ii", cid, int(value))))
        except OSError:
            return False
        return True

    def close(self) -> None:
        if self._fd >= 0:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = -1


def open_linux_camera(name: str, path: str, opener=os.open, cameras=None, ioctl=None) -> LinuxCameraControl | None:
    """The V4L2 camera at this device path (else the one with this name), or None when it can't turn."""
    if not path.startswith("/dev/video"):
        if cameras is None:
            from sprigcast.sources.camera import v4l2_cameras

            cameras = v4l2_cameras()
        found = next((c for c in cameras if c.name == name), None)
        path = found.path if found is not None else ""
    if not path:
        return None
    try:
        fd = opener(path, os.O_RDWR | os.O_NONBLOCK)
    except OSError as exc:
        log.info("camera controls: %s could not be opened (%s)", name or path, exc)
        return None
    control = LinuxCameraControl(fd, ioctl)
    if not any(control.range(prop) for prop in (PAN, TILT, ZOOM)):
        control.close()
        return None  # this camera has no pan, tilt or zoom
    return control


# macOS: SprigCastCameraMove ----------------------------------------------------------------------------------

MAC_HELPER = "SprigCastCameraMove"
MAC_ENV = "SPRIGCAST_CAMERA_MOVE_HELPER"  # another helper, for tests and development
MAC_NAMES = {PAN: "pan", TILT: "tilt", ZOOM: "zoom"}
MAC_TIMEOUT_S = 5.0  # a stuck USB request mustn't hold a camera move forever


def mac_helper_path():
    """The helper inside SprigCast.app (Contents/MacOS, next to the launcher), or MAC_ENV's."""
    from pathlib import Path

    given = os.environ.get(MAC_ENV)
    if given:
        return Path(given) if Path(given).exists() else None
    try:
        contents = Path(sys.executable).resolve().parents[3]  # Contents/Resources/python/bin/python3.12
    except IndexError:
        return None
    found = contents / "MacOS" / MAC_HELPER
    return found if found.exists() else None


class MacCameraControl:
    """One USB webcam's pan, tilt and zoom on a Mac, through the helper: its ranges from its first lines, then one
    answer line for each get or set."""

    def __init__(self, process, ranges: dict[int, tuple[int, int, int, int]]):
        self._process = process
        self._ranges = ranges

    def range(self, prop: int) -> tuple[int, int, int, int] | None:
        return self._ranges.get(prop) if self._process is not None else None

    def _ask(self, line: str) -> str:
        if self._process is None:
            return ""
        try:
            self._process.stdin.write(line + "\n")
            self._process.stdin.flush()
            return (self._process.stdout.readline() or "").strip()
        except (OSError, ValueError):
            self.close()
            return ""

    def get(self, prop: int) -> int | None:
        if prop not in self._ranges:
            return None
        answer = self._ask(f"get {MAC_NAMES[prop]}").split()
        return int(answer[1]) if len(answer) == 2 and answer[0] == "value" else None

    def set(self, prop: int, value: int) -> bool:
        if prop not in self._ranges:
            return False
        return self._ask(f"set {MAC_NAMES[prop]} {int(value)}") == "ok"

    def close(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        try:
            process.stdin.close()
            process.wait(timeout=MAC_TIMEOUT_S)
        except Exception:  # noqa: BLE001 stuck on the camera: it goes anyway
            process.kill()


def open_mac_camera(name: str, helper=None, popen=None) -> MacCameraControl | None:
    """The USB webcam with this name (AVFoundation's, as the camera list shows it), or None when it can't turn."""
    import subprocess

    helper = helper if helper is not None else mac_helper_path()
    if helper is None or not name:
        return None
    try:
        process = (popen or subprocess.Popen)([str(helper), name], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                              stderr=subprocess.DEVNULL, text=True, bufsize=1)
    except OSError as exc:
        log.info("camera controls: the Mac helper didn't start (%s)", exc)
        return None
    words = {v: k for k, v in MAC_NAMES.items()}
    ranges: dict[int, tuple[int, int, int, int]] = {}
    while True:
        line = (process.stdout.readline() or "").strip()
        parts = line.split()
        if parts[:1] == ["range"] and len(parts) == 6 and parts[1] in words:
            try:
                lo, hi, step, default = (int(x) for x in parts[2:])
            except ValueError:
                continue
            ranges[words[parts[1]]] = (lo, hi, max(1, step), default)
            continue
        if line == "ready" and ranges:
            return MacCameraControl(process, ranges)
        log.info("camera controls: %s can't turn on this Mac (%s)", name or "the camera",
                 line[5:] if line.startswith("none ") else "no answer")
        MacCameraControl(process, {}).close()
        return None


def open_camera(name: str, path: str, index: int | None,
                ) -> CameraControl | LinuxCameraControl | MacCameraControl | None:
    """The camera with this device path (else the index-th video device, the order the camera list uses).
    None when the camera has no controls the system can turn."""
    if sys.platform.startswith("linux"):
        return open_linux_camera(name, path)
    if sys.platform == "darwin":
        return open_mac_camera(name)
    if sys.platform != "win32":
        return None
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx(None, 0)  # this worker thread joins the multi-threaded apartment
    devices, listing, context = c_void_p(), c_void_p(), c_void_p()
    try:
        if ole32.CoCreateInstance(byref(_guid(_CLSID_SYSTEM_DEVICE_ENUM)), None, 1,
                                  byref(_guid(_IID_CREATE_DEV_ENUM)), byref(devices)) != 0:
            return None
        _method(devices, 3, ctypes.HRESULT, POINTER(_GUID), POINTER(c_void_p), c_ulong)(
            devices, byref(_guid(_CLSID_VIDEO_INPUT_CATEGORY)), byref(listing), 0)
        if not listing.value:
            return None  # no cameras at all
        ole32.CreateBindCtx(0, byref(context))
        by_index = None
        at = 0
        while True:
            moniker, fetched = c_void_p(), c_ulong()
            _method(listing, 3, ctypes.HRESULT, c_ulong, POINTER(c_void_p), POINTER(c_ulong))(
                listing, 1, byref(moniker), byref(fetched))
            if not fetched.value:
                break
            shown = c_void_p()
            text = ""
            try:
                _method(moniker, 20, ctypes.HRESULT, c_void_p, c_void_p, POINTER(c_void_p))(
                    moniker, context, None, byref(shown))
                text = ctypes.wstring_at(shown.value) if shown.value else ""
                ole32.CoTaskMemFree(shown)
            except OSError:
                pass
            if path_matches(text, path):
                _release(by_index)
                return _controls(moniker, context)
            if index is not None and at == index and by_index is None:
                by_index = moniker
            else:
                _release(moniker)
            at += 1
        if by_index is not None:
            return _controls(by_index, context)
        return None
    except OSError as exc:
        log.info("camera controls: %s could not be opened (%s)", name or "camera", exc)
        return None
    finally:
        _release(context)
        _release(listing)
        _release(devices)


def _controls(moniker: c_void_p, context: c_void_p) -> CameraControl | None:
    filt, control = c_void_p(), c_void_p()
    try:
        _method(moniker, 8, ctypes.HRESULT, c_void_p, c_void_p, POINTER(_GUID), POINTER(c_void_p))(
            moniker, context, None, byref(_guid(_IID_BASE_FILTER)), byref(filt))
        _method(filt, 0, ctypes.HRESULT, POINTER(_GUID), POINTER(c_void_p))(
            filt, byref(_guid(_IID_CAMERA_CONTROL)), byref(control))
    except OSError:
        _release(filt)
        return None  # this camera has no pan, tilt or zoom
    finally:
        _release(moniker)
    return CameraControl(control, filt)
