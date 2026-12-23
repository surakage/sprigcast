"""SprigCast Camera on a Mac: a camera extension that apps list as a webcam (FaceTime, Zoom, browsers).

The camera is a system extension inside SprigCast.app (packaging/unix/mac_camera_extension.m). Setting it up asks
macOS to turn it on (the app's own program, "SprigCast --camera install"); macOS then asks the person once to allow
it under System Settings > General > Login Items & Extensions. macOS turns on system extensions only for an app in
the Applications folder.

While the camera is on, SprigCast's feed helper (Contents/MacOS/SprigCastCameraFeed, mac_camera_feed.m) hands the
camera NV12 frames at CAMERA_SIZE: the same frames the Windows and Linux cameras get (output/virtualcam.py). The
frames go through a shared file of SLOTS pictures, so a 1080p frame never crosses a pipe; stdin says which slot holds
a new one, and the helper says when it is done with it and whether an app is watching. SprigCast makes camera
frames only while one is.
"""

from __future__ import annotations

import logging
import mmap
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

LABEL = "SprigCast Camera"
EXTENSION = "com.slothbloom.sprigcast.camera.systemextension"
FEED = "SprigCastCameraFeed"
ENV = "SPRIGCAST_CAMERA_FEED"  # another feed helper, for tests and development
CAMERA_SIZE = (1920, 1080)  # what apps get; another shape is boxed inside it
SLOT = CAMERA_SIZE[0] * CAMERA_SIZE[1] * 3 // 2
SLOTS = 3
CHECK_TTL_S = 2.0  # installed() is asked every tenth of a second while setup waits
RESTART_S = 5.0  # a feed helper that stopped is started again after this long
SETTINGS_PAGE = "x-apple.systempreferences:com.apple.LoginItems-Settings.extension"
APPLICATIONS = "Move SprigCast to your Applications folder, open it from there, then try again."
MISSING = "This copy of SprigCast came without the camera. Download the latest one."
NOT_IN_APPLICATIONS = 4  # OSSystemExtensionErrorUnsupportedParentBundleLocation


# Where things are -------------------------------------------------------------------------

def contents() -> Path | None:
    """SprigCast.app/Contents of the running app (Python is Contents/Resources/python/bin/python3.12)."""
    try:
        found = Path(sys.executable).resolve().parents[3]
    except IndexError:
        return None
    return found if found.name == "Contents" else None


def feed_path() -> Path | None:
    given = os.environ.get(ENV)
    if given:
        return Path(given) if Path(given).exists() else None
    base = contents()
    found = base / "MacOS" / FEED if base else None
    return found if found and found.exists() else None


def extension_path() -> Path | None:
    base = contents()
    found = base / "Library" / "SystemExtensions" / EXTENSION if base else None
    return found if found and found.is_dir() else None


def launcher_path() -> Path | None:
    base = contents()
    found = base / "MacOS" / "SprigCast" if base else None
    return found if found and found.exists() else None


def bundled() -> bool:
    """Whether this copy of SprigCast carries the camera (a build with the camera's signing profiles)."""
    return sys.platform == "darwin" and feed_path() is not None and extension_path() is not None


def in_applications(base: Path | None = None) -> bool:
    """Whether the app is in /Applications, the only place macOS turns on a system extension from."""
    base = base if base is not None else contents()
    if base is None:
        return False
    return str(base.parent.resolve()).startswith("/Applications/")


def supported() -> tuple[bool, str]:
    if not bundled():
        return False, MISSING
    if not in_applications() or _refused_location:
        return False, APPLICATIONS
    return True, ""


_refused_location = False  # macOS said the app isn't somewhere it turns cameras on from (a moved or odd path)


# Is it on -----------------------------------------------------------------------------------

_checked: tuple[float, bool] | None = None
_checking = threading.Lock()


def _check(run=subprocess.run, clock=time.monotonic) -> bool:
    global _checked
    feed = feed_path()
    found = False
    if feed is not None:
        try:
            found = run([str(feed), "--check"], capture_output=True, timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            found = False
    if _checked is None or _checked[1] != found:
        log.info("virtual camera: SprigCast Camera is %s", "on" if found else "not on")
    _checked = (clock(), found)
    return found


def known() -> bool:
    """Whether installed() has an answer without running the helper (the first look is done)."""
    return _checked is not None


def installed(fresh: bool = False, run=subprocess.run, clock=time.monotonic) -> bool:
    """Whether macOS lists SprigCast Camera (the feed helper's --check). Asked often while setup waits, so after
    the first answer it is looked up again on a worker every CHECK_TTL_S and the last answer is given meanwhile."""
    if _checked is None or fresh:
        return _check(run, clock)
    last = _checked[1]
    if clock() - _checked[0] >= CHECK_TTL_S and _checking.acquire(blocking=False):
        def again():
            try:
                _check(run, clock)
            finally:
                _checking.release()
        threading.Thread(target=again, name="camera-check", daemon=True).start()
    return last


# Turning it on and off ------------------------------------------------------------------------

def _ask(what: str, popen=subprocess.Popen, opener=None) -> bool:
    """Run "SprigCast --camera <what>" and follow what it prints (macos_camera_install.m). True if it started."""
    launcher = launcher_path()
    if launcher is None:
        return False
    try:
        proc = popen([str(launcher), "--camera", what], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL, text=True, start_new_session=True)
    except OSError as exc:
        log.info("virtual camera: %s didn't start (%s)", what, exc)
        return False
    log.info("virtual camera: asking macOS to %s SprigCast Camera", "turn on" if what == "install" else "remove")
    open_settings = opener or (lambda: subprocess.Popen(["open", SETTINGS_PAGE]))

    def follow():
        global _checked, _refused_location
        for line in proc.stdout:
            word = line.strip()
            if not word:
                continue
            log.info("virtual camera: macOS says %s", word)
            if word == "approval":
                try:
                    open_settings()  # where the person allows it
                except OSError:
                    pass
            if word == f"failed {NOT_IN_APPLICATIONS}":
                _refused_location = True  # supported() now says to move the app
            if word in ("done", "reboot") or word.startswith("failed"):
                _checked = None  # look again
        proc.wait()

    threading.Thread(target=follow, name="camera-setup", daemon=True).start()
    return True


def set_up() -> bool:
    """Ask macOS to turn the camera on. True if the request started; the camera appears once they allow it."""
    return _ask("install")


def remove() -> bool:
    return _ask("remove")


# Feeding it frames ------------------------------------------------------------------------------

class FeedBlock:
    """The feed helper, in the shape VirtualCamera expects of the Windows camera's shared block: the size it wants
    (CAMERA_SIZE), a heartbeat (now while an app watches, else none) and write()."""

    name = ""  # no native-engine link: frames come through VirtualCamera._on_frame

    def __init__(self, proc, frames: mmap.mmap, path: str, size: tuple[int, int] = CAMERA_SIZE, clock=None):
        self.proc, self.frames, self.path, self.size = proc, frames, path, size
        self._clock = clock or (lambda: int(time.monotonic() * 1000))
        self._lock = threading.Lock()
        self._busy: set[int] = set()  # slots the helper hasn't read yet
        self._next = 0
        self.watching = False
        self.ready = False
        self.closed = False
        self._shut = False  # close() ran
        self.error = ""
        self._reader = threading.Thread(target=self._read, name="camera-feed", daemon=True)
        self._reader.start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            if isinstance(line, bytes):
                line = line.decode("utf-8", "replace")
            word, _, rest = line.strip().partition(" ")
            if word == "done":
                with self._lock:
                    self._busy.discard(int(rest) if rest.lstrip("-").isdigit() else -1)
            elif word == "watching":
                watching = rest == "1"
                if watching != self.watching:
                    log.info("virtual camera: %s", "an app is watching" if watching else "no app is watching")
                self.watching = watching
            elif word == "ready":
                self.ready = True
                self._forget_file()
        with self._lock:
            self.closed = True
        code = self.proc.wait()
        if code:
            log.info("virtual camera: the feed helper stopped (%s)", {2: "SprigCast Camera isn't on",
                     3: "macOS refused the feed"}.get(code, f"exit {code}"))

    def _forget_file(self) -> None:
        try:
            os.unlink(self.path)  # both sides have it mapped: the name isn't needed any more
        except OSError:
            pass

    @property
    def valid(self) -> bool:
        return not self.closed and self.proc.poll() is None

    def wanted(self) -> tuple[int, int]:
        return self.size if self.valid else (0, 0)

    def heartbeat(self) -> int:
        return self._clock() if self.valid and self.watching else 0

    def write(self, width: int, height: int, nv12) -> bool:
        n = width * height * 3 // 2
        if len(nv12) < n or n > SLOT or not self.watching:
            return False
        with self._lock:
            if self.closed:
                return False
            slot = next((s % SLOTS for s in range(self._next, self._next + SLOTS) if s % SLOTS not in self._busy),
                        None)
            if slot is None:
                return False  # the helper is behind: this frame is skipped
            data = nv12[:n] if isinstance(nv12, (bytes, bytearray)) else memoryview(nv12).cast("B")[:n]
            self.frames[slot * SLOT: slot * SLOT + n] = data
            self._busy.add(slot)
            self._next = slot + 1
            try:
                self.proc.stdin.write(f"frame {slot} {width} {height}\n".encode())
                self.proc.stdin.flush()
            except (OSError, ValueError) as exc:
                self._busy.discard(slot)
                if str(exc) != self.error:
                    self.error = str(exc)
                    log.info("virtual camera: the feed helper refused a frame (%s)", exc)
                return False
        return True

    def close(self) -> None:
        with self._lock:
            if self._shut:
                return
            self.closed = self._shut = True
        try:
            self.proc.stdin.close()  # the helper stops when its stdin closes
        except (OSError, ValueError):
            pass
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self._forget_file()
        try:
            self.frames.close()
        except (BufferError, ValueError):
            pass


_last_start = -RESTART_S


def open_block(popen=subprocess.Popen, clock=time.monotonic) -> FeedBlock | None:
    """The feed helper, started, or None while the camera isn't on (or a helper stopped a moment ago)."""
    global _last_start
    feed = feed_path()
    if feed is None or clock() - _last_start < RESTART_S:
        return None
    _last_start = clock()
    fd, path = tempfile.mkstemp(prefix="sprigcast-camera-", suffix=".frames")
    try:
        os.ftruncate(fd, SLOT * SLOTS)
        frames = mmap.mmap(fd, SLOT * SLOTS)
    except OSError as exc:
        os.close(fd)
        os.unlink(path)
        log.info("virtual camera: no room for the camera's frames (%s)", exc)
        return None
    os.close(fd)
    try:
        proc = popen([str(feed), path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                     text=False)
    except OSError as exc:
        frames.close()
        os.unlink(path)
        log.info("virtual camera: the feed helper didn't start (%s)", exc)
        return None
    return FeedBlock(proc, frames, path)
