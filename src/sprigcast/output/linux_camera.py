"""SprigCast Camera on Linux: a v4l2loopback device named "SprigCast Camera" that apps list as a webcam.

v4l2loopback is the kernel module every Linux virtual camera uses (Ubuntu: the v4l2loopback-dkms package).
Setting the camera up loads it with SprigCast's name (one administrator prompt through pkexec) and leaves two small
files so it comes back after a restart. While the camera is on, SprigCast writes NV12 frames to the device: the
same frames the Windows camera gets (output/virtualcam.py VirtualCamera), at CAMERA_SIZE.

exclusive_caps=1 makes the device show up as a camera only once SprigCast is writing to it, which browsers and
Zoom need to list it at all.
"""

from __future__ import annotations

import fcntl
import logging
import os
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

LABEL = "SprigCast Camera"
OPTIONS = f'devices=1 card_label="{LABEL}" exclusive_caps=1'
CAMERA_SIZE = (1920, 1080)  # what apps get; another shape is boxed inside it
SYS = Path("/sys/class/video4linux")
INSTALL = ("Install v4l2loopback to use SprigCast Camera (Ubuntu: sudo apt install v4l2loopback-dkms), "
           "then try again.")

# videodev2.h: VIDIOC_S_FMT with a v4l2_format for an output device (struct v4l2_format is 208 bytes on 64-bit)
V4L2_BUF_TYPE_VIDEO_OUTPUT = 2
V4L2_FIELD_NONE = 1
V4L2_COLORSPACE_REC709 = 3
V4L2_QUANTIZATION_LIM_RANGE = 2
FORMAT_SIZE = 208
VIDIOC_S_FMT = (3 << 30) | (FORMAT_SIZE << 16) | (ord("V") << 8) | 5
NV12 = int.from_bytes(b"NV12", "little")


def device() -> str | None:
    """/dev/videoN of the SprigCast Camera loopback device, or None when it isn't loaded."""
    try:
        entries = sorted(SYS.iterdir())
    except OSError:
        return None
    for entry in entries:
        try:
            if (entry / "name").read_text(encoding="utf-8", errors="replace").strip() == LABEL:
                return f"/dev/{entry.name}"
        except OSError:
            continue
    return None


def module_available() -> bool:
    """Whether v4l2loopback is installed (loaded or loadable)."""
    if Path("/sys/module/v4l2loopback").exists():
        return True
    if not shutil.which("modinfo"):
        return False
    try:
        return subprocess.run(["modinfo", "v4l2loopback"], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def supported() -> tuple[bool, str]:
    if device() is not None:
        return True, ""
    if not module_available():
        return False, INSTALL
    if not shutil.which("pkexec"):
        return False, f"Load the camera once with: sudo modprobe v4l2loopback {OPTIONS}"
    return True, ""


def setup_script() -> str:
    """What the administrator prompt runs: load the module with SprigCast's name and keep it for later starts.
    A v4l2loopback already loaded for another app (OBS's camera) gets one more device instead."""
    keep = (f"echo v4l2loopback > /etc/modules-load.d/sprigcast-camera.conf && "
            f"echo 'options v4l2loopback {OPTIONS}' > /etc/modprobe.d/sprigcast-camera.conf")
    add = (f'if [ -d /sys/module/v4l2loopback ]; then v4l2loopback-ctl add -n "{LABEL}" -x 1 2>/dev/null || '
           f'v4l2loopback-ctl add --name "{LABEL}" --exclusive-caps 1; '
           f"else modprobe v4l2loopback {OPTIONS} && {keep}; fi")
    return add


def set_up() -> bool:
    """Start the administrator prompt (pkexec). True if it started; the device appears once they say yes."""
    if not shutil.which("pkexec"):
        return False
    try:
        subprocess.Popen(["pkexec", "sh", "-c", setup_script()], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        log.info("virtual camera: setup didn't start (%s)", exc)
        return False
    log.info("virtual camera: setting up v4l2loopback (administrator prompt)")
    return True


def remove() -> bool:
    """Unload the camera and forget it for later starts (one administrator prompt)."""
    if not shutil.which("pkexec"):
        return False
    script = ("rm -f /etc/modules-load.d/sprigcast-camera.conf /etc/modprobe.d/sprigcast-camera.conf; "
              "modprobe -r v4l2loopback 2>/dev/null || true")
    try:
        subprocess.Popen(["pkexec", "sh", "-c", script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return False
    return True


def pix_format(width: int, height: int) -> bytes:
    """A struct v4l2_format for NV12 output at this size (type, then the union at offset 8)."""
    pix = struct.pack("<12I", width, height, NV12, V4L2_FIELD_NONE, width, width * height * 3 // 2,
                      V4L2_COLORSPACE_REC709, 0, 0, 0, V4L2_QUANTIZATION_LIM_RANGE, 0)
    raw = struct.pack("<I4x", V4L2_BUF_TYPE_VIDEO_OUTPUT) + pix
    return raw + bytes(FORMAT_SIZE - len(raw))


class LoopbackBlock:
    """The device, in the shape VirtualCamera expects of the Windows camera's shared block: the size it wants
    (CAMERA_SIZE), a heartbeat (always now: the device can't say who watches) and write()."""

    name = ""  # no native-engine link: frames come through VirtualCamera._on_frame

    def __init__(self, path: str, size: tuple[int, int] = CAMERA_SIZE, opener=os.open, clock=None):
        self.path, self.size = path, size
        self.fd = opener(path, os.O_WRONLY)
        self._format: tuple[int, int] | None = None
        self._lock = threading.Lock()
        self.closed = False
        self._clock = clock or (lambda: int(time.monotonic() * 1000))
        self.error = ""

    @property
    def valid(self) -> bool:
        return not self.closed

    def wanted(self) -> tuple[int, int]:
        return (0, 0) if self.closed else self.size

    def heartbeat(self) -> int:
        return 0 if self.closed else self._clock()

    def _set_format(self, width: int, height: int) -> None:
        fcntl.ioctl(self.fd, VIDIOC_S_FMT, bytearray(pix_format(width, height)))
        self._format = (width, height)

    def write(self, width: int, height: int, nv12) -> bool:
        n = width * height * 3 // 2
        if len(nv12) < n:
            return False
        with self._lock:
            if self.closed:
                return False
            try:
                if self._format != (width, height):
                    self._set_format(width, height)
                data = memoryview(nv12).cast("B")[:n] if not isinstance(nv12, (bytes, bytearray)) else nv12[:n]
                os.write(self.fd, data)
            except OSError as exc:
                if str(exc) != self.error:
                    self.error = str(exc)
                    log.info("virtual camera: %s refused a frame (%s)", self.path, exc)
                return False
        return True

    def close(self) -> None:
        with self._lock:
            if not self.closed:
                self.closed = True
                try:
                    os.close(self.fd)
                except OSError:
                    pass


_said_open = ""


def open_block() -> LoopbackBlock | None:
    """The camera device, opened for writing, or None while it isn't there."""
    global _said_open
    path = device()
    if path is None:
        return None
    try:
        return LoopbackBlock(path)
    except OSError as exc:
        if str(exc) != _said_open:
            _said_open = str(exc)
            log.info("virtual camera: %s can't be opened (%s)", path, exc)
        return None

