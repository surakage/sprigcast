"""Android Screen: an Android phone's screen over its USB cable, for mobile gaming streams.

Phone browsers can't share their screen, so this goes over the cable. With USB debugging on (once, in the
phone's Developer options), Android's own screen recorder (screenrecord, part of every Android) sends H.264 to
the PC through Android's USB tool (adb), and FFmpeg (PyAV) decodes it here: nothing is installed on the phone.

With the native engine its own player decodes it instead ("The engine's player" below): adb's bytes are passed on
to it over a socket on this PC as they come, so no picture goes through Python at all. On a tester's 4 GB PC
(2026-11-27) decoding and packing 30 pictures a second here was the busiest thing Python did.

screenrecord stops by itself after 3 minutes, so the next one starts a few seconds before that and takes over
once its first picture is in: the picture carries on without a gap. The phone's turn is checked every
TURN_CHECK_S too: screenrecord keeps the shape it started with (a landscape game came in squeezed into a portrait
picture, PC 2026-11-26), so a turn starts the next one at once, in the new shape.

The phone's sound (user 2026-11-26): screenrecord has none, so SprigCast copies its own small helper
(android/sound, built with the installer) to the phone's temporary folder and runs it as the USB debugging shell:
it sends what the phone plays as 48 kHz stereo PCM over the same cable, and the mixer reads it like a mic
(read_block). Android 11 or newer; nothing is installed, and the phone plays through SprigCast while it runs.

iPhones and iPads (user 2026-11-29: one Phone Screen for either phone): on a Mac a plugged-in iPhone is a video
device macOS shares with apps (sources/avfoundation.py, as QuickTime's movie recording uses it). Its serial here
is IPHONE + its name; "" takes the first phone of either kind. Windows and Linux have no such thing.
"""

from __future__ import annotations

import logging
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import sprigcore
from sprigcast.core.mailbox import Mailbox
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

SEGMENT_S = 170.0  # screenrecord's own limit is 180 s: the next one starts before that
RETRY_S = 2.0
IPHONE_REOPEN_MOST_S = 30.0  # an iPhone screen that opens but gives no picture: reopened at most this often
IPHONE_LOOK_S = 5.0  # a Mac leaf's look for its iPhone, then doubling while none is there ...
IPHONE_LOOK_MOST_S = 120.0  # ... up to this
# The leaf's line with no phone there. A Mac shows iPhones too (Maple, 0.6 build 4: "no Android phone" on a Mac).
NO_PHONE = ("no iPhone or Android phone connected by USB (unlock an iPhone and tap Trust)" if sys.platform == "darwin"
            else "no Android phone connected by USB")
DAMAGED_MOST = 50  # damaged pictures in a row from the phone: the recording starts again
IDLE_S = 0.1  # adb quiet this long: the picture the parser holds is shown
TURN_CHECK_S = 0.7  # how often the phone's turn is looked at while recording
WATCH_EVERY_S = 0.2  # how often the phone itself looks at its turn, sending each answer down one adb shell
WATCH_FRESH_S = 1.0  # the watcher's answer older than this (it stopped): looked at the old way
WATCH_MARK = "SPRIGCAST-LOOK"
FIRST_PICTURE_S = 6.0  # a new recording sends its first picture at once: none this long and it is started again
HOLD_MOST_S = 3.0  # a turned phone's last good picture stays at most this long while the next recording starts
BOXED = 0.3  # dark this far in from both ends of the long side: the other shape boxed inside this one
_TURN_WORDS = "'SurfaceOrientation|orientation=|mCurrentRotation|mRotation='"  # grep on the phone: a short answer
SIZES = (("720p", 1280), ("1080p", 1920))
DEFAULTS: dict[str, Any] = {"serial": "", "longest": 1280, "bitrate_kbps": 8000, "sound": True, "trim": True, "fill": True,
                            "monitor": True}  # you hear the phone through the PC (Android plays it here, not there)
TRIM_EVERY_S = 1.0
TRIM_SURE = 3
TRIM_MOST = 0.08  # of a side: more than that is the picture being dark, not a bar
TRIM_LEAST = 8  # pixels: less than that isn't worth a pass over every picture, and came and went with what was on
# the screen (a tester's stream, 2026-11-27: 2 pixels on, off, on another side, each one a new picture size)
DARK = 28  # luma (16 is video black)
SOUND_JAR = "sprigcast-sound.jar"
SOUND_ON_PHONE = "/data/local/tmp/sprigcast-sound.jar"
SOUND_CLASS = "com.slothbloom.sprigcast.Sound"
SOUND_START = b"SPRIGCAST-SOUND-START\n"  # the helper's line just before its sound
SOUND_RATE = 48000
DECLICK_FRAMES = 240  # 5 ms at 48 kHz: the phone's sound eases down where it runs dry, so it doesn't pop
SHOW_AFTER_S = 0.25  # each picture (and the sound with it) shows this late, so the pictures the phone sends
# while it turns, before SprigCast knows (sideways, the phone's own spinning screenshot, the old shape: PC
# 2026-11-26), are taken back before they ever show
SOUND_KEEP_S = 0.25  # more than this waiting (the mixer fell behind): the oldest goes, so it never lags
SOUND_RETRY_S = 3.0
SOUND_SHORT_S = 10.0  # the helper ending sooner than this "ended at once"
SOUND_RETRY_MOST_S = 60.0
AUD = b"\x00\x00\x00\x01\x09\xf0"  # an access unit delimiter: tells the engine's reader the picture before it is whole
ENGINE_OPTIONS = "analyzeduration=0:probesize=32"  # the engine's reader starts on the first bytes, not after 5 s of them
ENGINE_ACCEPT_S = 5.0  # the engine's player connects in a few ms; longer than this and Python decodes instead
ENGINE_SEND_S = 5.0
_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

# Google's adb isn't shipped with SprigCast: one already on the PC is used, or it's downloaded from Google when
# you ask (app/android_screen_dialog.py), into ADB_HOME (SprigCast's app data; main.py sets it).
ADB_HOME: Path | None = None
ADB_TERMS_URL = "https://developer.android.com/studio/terms"
_ZIP_NAME = {"win32": "windows", "darwin": "darwin"}.get(sys.platform, "linux")
ADB_URL = f"https://dl.google.com/android/repository/platform-tools-latest-{_ZIP_NAME}.zip"
KEEP = ("adb", "adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll", "NOTICE.txt", "source.properties")


ADB_KNOWN_S = 60.0  # adb's place, once found, is used this long before it's looked at again
ADB_NONE_S = 10.0  # ... and "not on this PC" this long
_adb_known: tuple[float, Path | None, str | None] | None = None  # (when, ADB_HOME then, where)


def find_adb(fresh: bool = False) -> str | None:
    """Google's adb (look_for_adb), remembered: looking walks every folder on PATH, 0.7-1.1 s each time on a
    tester's hard disk, and the leaf asked each time it tried the phone and the pop-up each time it looked (the
    window stopped answering, 2026-11-27). `fresh` looks again now (adb was just downloaded)."""
    global _adb_known
    known, now = _adb_known, time.monotonic()
    if known is not None and not fresh and known[1] == ADB_HOME and \
            now - known[0] < (ADB_KNOWN_S if known[2] else ADB_NONE_S):
        return known[2]
    found = look_for_adb()
    _adb_known = (now, ADB_HOME, found)
    return found


def look_for_adb() -> str | None:
    """Google's adb: one already on the PC (on PATH, Android Studio's SDK, scrcpy's folder) or the one
    SprigCast downloaded from Google for you (ADB_HOME)."""
    name = "adb.exe" if sys.platform == "win32" else "adb"
    found = shutil.which("adb")
    if found:
        return found
    places = []
    for home in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        if os.environ.get(home):
            places.append(Path(os.environ[home]) / "platform-tools" / name)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        places.append(Path(local) / "Android" / "Sdk" / "platform-tools" / name)
        places += sorted((Path(local) / "Microsoft" / "WinGet" / "Packages").glob(f"Genymobile.scrcpy*/*/{name}"))
    for scoop in (Path.home() / "scoop" / "apps" / "scrcpy" / "current", Path.home() / "scoop" / "shims"):
        places.append(scoop / name)
    # A Mac or Linux app opened from the Dock or menu doesn't get the Terminal's PATH, so Homebrew's adb and
    # Android Studio's weren't found there while the Terminal's worked (Bramble's Mac, build 41, 2026-12-04).
    places += [Path.home() / "Library" / "Android" / "sdk" / "platform-tools" / name,  # Android Studio, Mac
               Path.home() / "Android" / "Sdk" / "platform-tools" / name,  # Android Studio, Linux
               Path("/opt/homebrew/bin") / name, Path("/usr/local/bin") / name,  # Homebrew (Apple chip, Intel)
               Path("/opt/homebrew/share/android-commandlinetools/platform-tools") / name,
               Path("/usr/local/share/android-commandlinetools/platform-tools") / name]
    if ADB_HOME is not None:
        places.append(ADB_HOME / "platform-tools" / name)
    for place in places:
        if place.is_file():
            return str(place)
    return None


def install_adb(zip_path: Path, home: Path) -> Path:
    """Unpack adb from Google's platform-tools zip into home/platform-tools: adb, its two Windows libraries,
    Google's NOTICE.txt and the version file, nothing else. Returns adb's path. Raises OSError or ValueError."""
    import zipfile

    target = home / "platform-tools"
    target.mkdir(parents=True, exist_ok=True)
    adb = None
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            parts = Path(info.filename).parts
            if len(parts) != 2 or parts[0] != "platform-tools" or parts[1] not in KEEP:
                continue
            out = target / parts[1]
            part = out.with_name(out.name + ".part")
            with z.open(info) as src, part.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            os.replace(part, out)
            if parts[1] in ("adb", "adb.exe"):
                adb = out
                if sys.platform != "win32":
                    out.chmod(0o755)
    if adb is None:
        raise ValueError("adb wasn't in the download")
    global _adb_known
    _adb_known = None  # it's there now: looked for again
    return adb


def _run(args: list[str], timeout: float = 5.0) -> str:
    try:
        done = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.decode("utf-8", errors="replace")


def parse_devices(text: str) -> list[dict[str, str]]:
    """`adb devices -l` -> [{"serial", "state", "model"}]: state is "device" (ready), "unauthorized" (allow USB
    debugging on the phone) or "offline"."""
    found = []
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith("*"):
            continue
        model = next((p.split(":", 1)[1] for p in parts[2:] if p.startswith("model:")), "")
        found.append({"serial": parts[0], "state": parts[1], "model": model.replace("_", " ")})
    return found


IPHONE = "iphone:"  # an iPhone's serial: this, then the name macOS gives it


def list_iphones(quiet: bool = False) -> list[dict[str, str]]:
    """Plugged-in iPhones and iPads on a Mac, listed like Android phones (state "device": ready)."""
    if sys.platform != "darwin":
        return []
    from sprigcast.sources import avfoundation

    try:
        return [{"serial": IPHONE + name, "state": "device", "model": name} for name in
                avfoundation.phone_screens(quiet)]
    except Exception as exc:  # noqa: BLE001
        log.info("iPhones couldn't be listed: %s", exc)
        return []


def list_phones(adb: str | None = None) -> list[dict[str, str]]:
    adb = adb or find_adb()
    return (parse_devices(_run([adb, "devices", "-l"])) if adb else []) + list_iphones()


def sound_on(settings: dict[str, Any]) -> bool:
    """Whether the leaf brings the phone's sound (listed in Sound, mixed like a mic)."""
    return bool(settings.get("sound", True))


def sound_helper() -> Path | None:
    """The phone sound helper SprigCast ships (built into the installed package by packaging/build_windows.ps1;
    from source, android/sound/build), or None."""
    here = Path(__file__).resolve()
    for path in (here.with_name(SOUND_JAR), here.parents[3] / "android" / "sound" / "build" / SOUND_JAR):
        if path.is_file():
            return path
    return None


def _helper_notes(text: bytes) -> list[str]:
    """The helper's "sprigcast-sound: ..." lines (short, nothing personal in them)."""
    lines = text.decode("utf-8", "replace").splitlines()
    return [ln.split(":", 1)[1].strip()[:200] for ln in lines if ln.startswith("sprigcast-sound:")]


def pcm_to_float(data: bytes) -> np.ndarray:
    """48 kHz stereo 16-bit PCM -> N x 2 float32 (an odd byte or half a pair at the end is left out)."""
    usable = len(data) // 4 * 4
    return (np.frombuffer(data[:usable], dtype="<i2").astype(np.float32) / 32768.0).reshape(-1, 2)


def black_edges(y: np.ndarray) -> tuple[int, int, int, int]:
    """A picture's luma -> the black bars on its (left, top, right, bottom), even numbers, each at most TRIM_MOST
    of its side (none where more is dark)."""
    h, w = y.shape
    cols = y[::8, :].max(axis=0) < DARK
    rows = y[:, ::8].max(axis=1) < DARK

    def run(flags: np.ndarray, most: int) -> int:
        return trim_of(int(np.argmin(flags)) if not flags.all() else len(flags), most)

    return (run(cols, int(w * TRIM_MOST)), run(rows, int(h * TRIM_MOST)),
            run(cols[::-1], int(w * TRIM_MOST)), run(rows[::-1], int(h * TRIM_MOST)))


def boxed(y: np.ndarray) -> bool:
    """True when a picture's luma looks like the phone turned under a recording still in the old shape: the
    screen shrunk into the middle, with wide black on both ends of the long side and something lit between."""
    h, w = y.shape
    along = y[::8, :] if w >= h else y[:, ::8].T  # the long side across
    n = along.shape[1]
    ends = int(n * BOXED)
    if ends < 2:
        return False
    return bool(along[:, :ends].max() < DARK and along[:, n - ends:].max() < DARK
                and along[:, ends:n - ends].max() >= DARK * 2)


def crop_yuv(frame, left: int, top: int, right: int, bottom: int):
    """A 4:2:0 frame with its edges cut off (the size stays even across, and a multiple of 4 down)."""
    import av

    w, h = frame.width, frame.height
    a = frame.to_ndarray(format="yuv420p")
    nw = (w - left - right) // 2 * 2
    nh = (h - top - bottom) // 4 * 4
    if nw < 16 or nh < 16 or h % 2 or w % 2:
        raise ValueError("too small to trim")
    y = a[:h]
    u = a[h:h + h // 4].reshape(h // 2, w // 2)
    v = a[h + h // 4:h + h // 2].reshape(h // 2, w // 2)
    l2, t2 = left // 2, top // 2
    out = np.concatenate([y[top:top + nh, left:left + nw],
                          np.ascontiguousarray(u[t2:t2 + nh // 2, l2:l2 + nw // 2]).reshape(nh // 4, nw),
                          np.ascontiguousarray(v[t2:t2 + nh // 2, l2:l2 + nw // 2]).reshape(nh // 4, nw)])
    return av.VideoFrame.from_ndarray(out, format="yuv420p")


def trim_of(n: int, most: int) -> int:
    """A dark run of n pixels from a side -> what's trimmed there (see black_edges)."""
    return n // 2 * 2 if TRIM_LEAST <= n <= most else 0


def look_edges(look) -> tuple[int, int, int, int]:
    """black_edges from the engine's look at a picture (sprigcore.MediaLook: dark runs from each side)."""
    w, h = int(look.width), int(look.height)
    return (trim_of(look.left, int(w * TRIM_MOST)), trim_of(look.top, int(h * TRIM_MOST)),
            trim_of(look.right, int(w * TRIM_MOST)), trim_of(look.bottom, int(h * TRIM_MOST)))


def look_boxed(look) -> bool:
    """boxed from the engine's look at a picture."""
    w, h = int(look.width), int(look.height)
    n, first, last = (w, look.left, look.right) if w >= h else (h, look.top, look.bottom)
    ends = int(n * BOXED)
    return bool(ends >= 2 and ends <= first < n and last >= ends and look.brightest >= DARK * 2)


class Pictures:
    """adb's H.264 as it comes -> whole pictures (access units), so a delimiter can follow each one and the
    engine's reader shows it without waiting for the next (a still screen sends no next one)."""

    def __init__(self) -> None:
        self._data = bytearray()
        self._at = 0  # start codes before this have been looked at
        self.open = False  # the picture being gathered has picture data in it

    def feed(self, data: bytes) -> bytes:
        """Every whole picture so far ("" when there is none yet)."""
        buf = self._data
        buf += data
        cut = 0
        while True:
            p = buf.find(b"\x00\x00\x01", self._at)
            if p < 0:
                self._at = max(self._at, len(buf) - 2)
                break
            if p + 4 >= len(buf):  # its first bytes aren't in yet
                self._at = p
                break
            kind = buf[p + 3] & 0x1F
            picture = kind in (1, 5)
            # A new picture starts at its settings (SPS, PPS, SEI), a delimiter, or a slice that begins at the
            # picture's first block (first_mb_in_slice 0 is a single 1 bit).
            if self.open and (kind in (6, 7, 8, 9) or (picture and buf[p + 4] & 0x80)):
                cut = p - 1 if p > 0 and buf[p - 1] == 0 else p
                self.open = False
            if picture:
                self.open = True
            self._at = p + 3
        if not cut:
            return b""
        out = bytes(buf[:cut])
        del buf[:cut]
        self._at -= cut
        return out

    def rest(self) -> bytes:
        """What's held, taken as a whole picture (adb has been quiet: nothing more of it is coming)."""
        out = bytes(self._data)
        self._data.clear()
        self._at, self.open = 0, False
        return out


def use_engine() -> bool:
    """True when the engine's own player decodes the phone's screen (wherever it reads cameras itself);
    SPRIGCAST_NO_NATIVE_PHONE=1 keeps decoding in Python."""
    return not os.environ.get("SPRIGCAST_NO_NATIVE_PHONE") and sprigcore.use_native_camera()


class _Engine:
    """The engine's player and the socket adb's bytes go to it on."""

    def __init__(self, player) -> None:
        self.player = player
        self.lock = threading.RLock()  # who sends, and where to
        self.server: socket.socket | None = None
        self.conn: socket.socket | None = None
        self.shape: tuple[int, int] | None = None  # the recording size the connection carries
        self.looked = 0  # the last look taken (sprigcore.MediaLook.serial)
        self.crop = (0, 0, 0, 0)
        self.held = False

    def close(self) -> None:
        with self.lock:
            sockets, self.conn, self.server = (self.conn, self.server), None, None
        for s in sockets:
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass
        self.player.close()


def parse_size(text: str) -> tuple[int, int] | None:
    """`wm size` -> the size the screen draws at now (an override wins over the physical size)."""
    sizes = dict(re.findall(r"(Physical|Override) size:\s*(\d+x\d+)", text))
    found = sizes.get("Override") or sizes.get("Physical")
    if not found:
        return None
    w, h = (int(v) for v in found.split("x"))
    return w, h


def parse_turned(text: str) -> bool | None:
    """`dumpsys input` (or `dumpsys window displays`) -> True when the screen is turned a quarter (landscape on a
    phone), None when it doesn't say. Older Androids write "SurfaceOrientation: 1"; newer ones dropped that line
    and write "orientation=ROTATION_90" on the display's viewport (the phone was always taken as portrait, PC
    2026-11-26), or "mCurrentRotation=ROTATION_90" for the window manager. The display's viewport is asked first:
    it turns with the screen, while a phone with a pen (Galaxy S25 Ultra, Android 16) lists the pen's own
    SurfaceOrientation first, which caught up only now and then (build 8: landscape seen 45 s late)."""
    for pattern in (r"Viewport INTERNAL\b[^\n]*?orientation=(?:ROTATION_)?(\d+)", r"SurfaceOrientation:\s*(?:ROTATION_)?(\d+)",
                    r"mCurrentRotation=(?:ROTATION_)?(\d+)", r"\bmRotation=(?:ROTATION_)?(\d+)"):
        found = re.search(pattern, text)
        if found:
            return found.group(1) in ("1", "3", "90", "270")
    return None


def record_size(screen: tuple[int, int], turned: bool, longest: int) -> tuple[int, int]:
    """The size to record: the screen as it's shown now, its longest side at most `longest`, both sides a
    multiple of 16 (what phone encoders take)."""
    w, h = screen
    if turned:
        w, h = h, w
    scale = min(1.0, longest / max(w, h))
    return max(16, round(w * scale / 16) * 16), max(16, round(h * scale / 16) * 16)


@register("android_screen")
class AndroidScreenSource(Source):
    """Settings: serial ("" = the first phone ready), longest (1280 or 1920), bitrate_kbps."""

    label = "Phone Screen"
    defaults = DEFAULTS
    channel_order = "BGR"
    # Not on any bloom on screen: the phone's screen isn't read (USB recording, decoding, sound) until it's shown
    # again (user rule: nothing uses resources when it isn't shown; Dew, Test Garden 0.6 build 5: it kept recording
    # over the cable while only another bloom was on air).
    sleeps = True

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frames: Mailbox = Mailbox()
        self._size = (1280, 720)
        self._iphones: list[str] = []  # a Mac's last look for iPhones (_iphone), and when to look again
        self._iphone_next = 0.0
        self._iphone_misses = 0
        self._iphone_empty = 0  # iPhone screen opens in a row that gave no picture (reopen backs off)
        self.status = "starting"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._rest_lock = threading.Lock()  # sleep/wake: stop and start happen on _resting, in the order asked
        self._resting: threading.Thread | None = None
        self._want_asleep = False
        self._closed = False  # stop() was called (removed or closed): sleep/wake leave it stopped
        self._lock = threading.Lock()
        self._current = 0  # the segment whose pictures show
        self._procs: dict[int, subprocess.Popen] = {}
        self.adb_path = None  # tests set it
        self.sound_jar: Path | None = None  # tests set it
        self.sound_note = ""  # why the phone's sound isn't coming ("" while it is, or before it's tried)
        self._sound_lock = threading.Lock()
        self._sound: list[np.ndarray] = []
        self._sound_frames = 0
        self._dry = True  # nothing handed on yet, or it ran dry: the next sound eases up (_declick)
        self._last = np.zeros(2, dtype=np.float32)
        self._sound_thread: threading.Thread | None = None
        self._sound_proc: subprocess.Popen | None = None
        self._sound_given_up = False
        self._where: tuple[str, str] | None = None
        self._trim = None  # ((width, height), (left, top, right, bottom)) taken off each picture
        self._trim_seen = None
        self._trims: dict[tuple[int, int], tuple[int, int, int, int]] = {}  # each shape's trim, kept for turning back
        self._trim_count = 0
        self._trim_at = 0.0
        self._hold: int | None = None  # this recording's pictures wait: the phone turned under it
        self._hold_at = 0.0
        self._not_turned: int | None = None  # this recording looked boxed but the phone hadn't turned
        self._look_now = threading.Event()  # a boxed picture: look at the phone's turn at once
        self._waiting: list[tuple] = []  # (when, recording, picture, order, size): shown SHOW_AFTER_S later
        self._watched: tuple[bool, float] | None = None  # (turned, when): the watcher's latest answer
        self._watch_proc: subprocess.Popen | None = None
        self._engine: _Engine | None = None  # the engine's player decodes it (use_engine)
        self._engine_refused = False  # the engine's player couldn't: Python decodes from now on

    # Source ---------------------------------------------------------------------------------------

    def start(self) -> None:
        self._closed = False
        self._go()

    def _go(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=f"android-{self.id}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._rest_lock:  # closed for good (or until start()): a sleep/wake still under way doesn't start it again
            self._closed, self._want_asleep = True, True
        self._halt()

    def _halt(self) -> None:
        self._stop.set()
        self._end_all()
        watch, self._watch_proc, self._watched = self._watch_proc, None, None
        if watch is not None:
            _end(watch)
        proc = self._sound_proc
        if proc is not None:
            _end(proc)
        if self._sound_thread is not None and self._sound_thread is not threading.current_thread():
            self._sound_thread.join(timeout=3)
        self._sound_thread = None
        self._sound_given_up = False
        with self._sound_lock:
            self._sound, self._sound_frames = [], 0
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=3)
        self._thread = None
        engine, self._engine = self._engine, None  # the render thread lets go of it; the engine keeps it until then
        if engine is not None:
            engine.close()

    def sleep(self) -> None:
        """Stopped on a thread of its own (stop() waits for adb and the reader); the render thread never waits."""
        self._rest(asleep=True)
        self.status = "paused (not on screen)"

    def wake(self) -> None:
        self._rest(asleep=False)

    def _rest(self, asleep: bool) -> None:
        with self._rest_lock:
            self._want_asleep = asleep
            if self._resting is not None and self._resting.is_alive():
                return  # the running one looks at _want_asleep again when it's done
            self._resting = threading.Thread(target=self._apply_rest, name=f"android-rest-{self.id}", daemon=True)
            self._resting.start()

    def _apply_rest(self) -> None:
        """Bring the source to what was last asked (asleep: stopped and its pictures let go; awake: started), until
        nothing newer was asked meanwhile."""
        done = None
        while True:
            with self._rest_lock:
                want = self._want_asleep
                if want == done:
                    self._resting = None
                    return
            if want:
                self._halt()
                self._frames = Mailbox()
            else:
                with self._rest_lock:  # stop() can't slip in between the look and the start (it takes this lock)
                    if not self._closed:
                        self.status = "starting"
                        self._go()
            done = want

    VIDEO_KEYS = ("serial", "longest", "bitrate_kbps")  # "trim" is read as each picture comes

    def update(self, settings: dict[str, Any]) -> None:
        """Only a change to the picture's settings starts the recording again: the Sound card's volume, mute and
        the rest are read from the settings as they are."""
        before = dict(self.settings)
        super().update(settings)
        if self._thread is None:
            return
        if any(before.get(k) != self.settings.get(k) for k in self.VIDEO_KEYS):
            self.stop()
            self.start()
        elif bool(before.get("sound", True)) != bool(self.settings.get("sound", True)):
            if not self.settings.get("sound", True):
                proc = self._sound_proc
                if proc is not None:
                    _end(proc)
                self.sound_note = ""
            self._sound_given_up = False
            if self.settings.get("sound", True) and self._where is not None:
                self._start_sound(*self._where)

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    # Sound: read by the mixer like a mic (read_block, gain) -------------------------------------------

    @property
    def gain(self) -> float:
        if not sound_on(self.settings) or self.settings.get("muted"):
            return 0.0
        return float(10 ** (float(self.settings.get("volume_db", 0.0)) / 20))

    def read_block(self, n: int) -> np.ndarray:
        out = np.zeros((n, 2), dtype=np.float32)
        filled = 0
        with self._sound_lock:
            # As late as the pictures (SHOW_AFTER_S): what's newer than that waits, so the two stay together.
            n_now = max(0, min(n, self._sound_frames - int(SHOW_AFTER_S * SOUND_RATE)))
            while filled < n_now and self._sound:
                chunk = self._sound[0]
                take = min(n_now - filled, len(chunk))
                out[filled:filled + take] = chunk[:take]
                filled += take
                if take == len(chunk):
                    self._sound.pop(0)
                else:
                    self._sound[0] = chunk[take:]
            self._sound_frames -= filled
            self._declick(out, filled)
        return out

    def _declick(self, out: np.ndarray, filled: int) -> None:
        """Where the phone's sound runs dry it eases down from its last sample, and where it comes back it eases
        up, instead of jumping: a phone turned while a game played popped each time, its sound held up a moment
        as its screen started again (Mac build 32, row 188). With the sound lock held."""
        ramp = DECLICK_FRAMES
        if filled and self._dry:
            k = min(ramp, filled)
            out[:k] *= np.linspace(0.0, 1.0, ramp, dtype=np.float32)[:k, None]
        if filled:
            self._last = out[filled - 1].copy()
            self._dry = False
        if filled < len(out):
            k = min(ramp, len(out) - filled)
            if np.any(self._last):
                out[filled:filled + k] = self._last[None, :] * np.linspace(1.0, 0.0, ramp, dtype=np.float32)[:k, None]
            self._last = np.zeros(2, dtype=np.float32)
            self._dry = True

    # With the engine's mixer the sound's lateness (SHOW_AFTER_S, to stay with the pictures) is kept queued in the
    # engine instead of here: Python held up for a moment (a busy 4 GB PC, 2026-11-27: "ran dry" up to 40 times in
    # 30 s) then plays from that queue, where before every late block was a gap.
    sound_ahead = int(SHOW_AFTER_S * SOUND_RATE)

    def read_ahead(self, n: int) -> np.ndarray | None:
        """The next n frames as they came, or None while the phone hasn't sent that many (nothing is made up)."""
        with self._sound_lock:
            if self._sound_frames < n:
                return None
            out = np.empty((n, 2), dtype=np.float32)
            filled = 0
            while filled < n:
                chunk = self._sound[0]
                take = min(n - filled, len(chunk))
                out[filled:filled + take] = chunk[:take]
                filled += take
                if take == len(chunk):
                    self._sound.pop(0)
                else:
                    self._sound[0] = chunk[take:]
            self._sound_frames -= n
        return out

    def _heard(self, samples: np.ndarray) -> None:
        with self._sound_lock:
            self._sound.append(samples)
            self._sound_frames += len(samples)
            while self._sound_frames > (SOUND_KEEP_S + SHOW_AFTER_S) * SOUND_RATE and len(self._sound) > 1:
                self._sound_frames -= len(self._sound.pop(0))

    def _start_sound(self, adb: str, serial: str) -> None:
        if not sound_on(self.settings) or self._sound_given_up:
            return
        if self._sound_thread is not None and self._sound_thread.is_alive():
            return
        jar = self.sound_jar or sound_helper()
        if jar is None:
            self.sound_note = "this copy of SprigCast has no phone sound helper"
            return
        self._sound_thread = threading.Thread(target=self._sound_run, args=(adb, serial, jar),
                                              name=f"android-{self.id}-sound", daemon=True)
        self._sound_thread.start()

    def _sound_run(self, adb: str, serial: str, jar: Path) -> None:
        """Copy the helper to the phone and read what it sends, again after a few seconds if it stops."""
        failed, pushed, copied = 0, "", False
        while not self._stop.is_set():
            if not self.settings.get("sound", True):
                return  # switched off (update ended the helper)
            if not copied or failed >= 2:  # once, and again if it keeps ending (the phone cleared it away)
                pushed = _run([adb, "-s", serial, "push", str(jar), SOUND_ON_PHONE], timeout=15)
                copied = True
            began = time.monotonic()
            command = [adb, "-s", serial, "exec-out", f"CLASSPATH={SOUND_ON_PHONE}", "app_process", "/",
                       SOUND_CLASS]
            try:
                proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        creationflags=_NO_WINDOW, bufsize=0)
            except OSError as exc:
                self.sound_note = f"couldn't start: {exc}"
                return
            self._sound_proc = proc
            # adb's exec-out sends what the helper writes to its error output down the same pipe: everything
            # before its SOUND_START line is text (notes, or why it couldn't), and only after it comes sound.
            # The sound is read in whole 4-byte frames, the odd bytes kept for the next read: dropping them
            # shifted every sample after and the phone's sound came as loud noise (meter at 0 dB, PC 2026-11-26).
            prelude, rest, started = b"", b"", False
            try:
                while not self._stop.is_set():
                    data = proc.stdout.read(SOUND_RATE // 50 * 4)  # 20 ms
                    if not data:
                        break
                    if not started:
                        prelude += data
                        at = prelude.find(SOUND_START)
                        if at < 0:
                            if len(prelude) > 64 * 1024:
                                prelude = prelude[-4096:]
                            continue
                        data, prelude = prelude[at + len(SOUND_START):], prelude[:at]
                        started = True
                        self.sound_note = ""
                        notes = _helper_notes(prelude)
                        log.info("%s: the phone's sound is coming%s", self.id,
                                 f" ({'; '.join(notes)})" if notes else "")
                    data = rest + data
                    usable = len(data) // 4 * 4
                    rest = data[usable:]
                    if usable:
                        self._heard(pcm_to_float(data[:usable]))
            except (OSError, ValueError):
                pass
            finally:
                _end(proc)
                self._sound_proc = None
            if self._stop.is_set():
                return
            said = b"" if started else prelude
            try:
                said += proc.stderr.read() or b""
            except (OSError, ValueError):
                pass
            line = next((n for n in _helper_notes(said) if "trying anyway" not in n), "")
            line = line or (pushed.strip().splitlines() or ["it stopped"])[-1][:200]
            self.sound_note = line
            if "Android 11" in line or "refused" in line:
                log.info("%s: no phone sound: %s", self.id, line)
                self._sound_given_up = True  # the phone can't: not tried again until the leaf restarts
                return
            # One that ends at once goes round later each time: a tester's ended every 3.4 s for the last 14
            # minutes of a stream, the helper copied to the phone again each time (2026-11-27).
            failed = failed + 1 if time.monotonic() - began < SOUND_SHORT_S else 0
            wait = min(SOUND_RETRY_S * 2 ** min(failed, 5), SOUND_RETRY_MOST_S) if failed else SOUND_RETRY_S
            if failed <= 1 or failed % 5 == 0:
                log.info("%s: the phone's sound stopped (%s); trying again%s", self.id, line,
                         f" in {wait:.0f} s (it has ended at once {failed} times)" if failed > 1 else "")
            self._stop.wait(wait)

    def video_frame(self) -> np.ndarray | None:
        engine = self._engine
        if engine is not None:  # read back for a picture Python needs itself
            if engine.shape is None:
                return None
            try:
                got = engine.player.video_frame()
            except sprigcore.NativeError:
                return None
            if got is None or isinstance(got, str):
                return None
            frame, self.channel_order = got
            return frame
        self._release()
        item = self._frames.take()
        if item is None:
            return None
        frame, self.channel_order = item
        return frame

    # The phone -----------------------------------------------------------------------------------

    def _adb(self) -> str | None:
        return self.adb_path or find_adb()

    def _phone(self, adb: str) -> str | None:
        phones = parse_devices(_run([adb, "devices", "-l"]))
        want = str(self.settings.get("serial") or "")
        ready = [p for p in phones if p["state"] == "device" and (not want or p["serial"] == want)]
        if ready:
            return ready[0]["serial"]
        if any(p["state"] == "unauthorized" for p in phones):
            self.status = "allow USB debugging on your phone"
        elif want and phones:
            self.status = "that phone isn't connected"
        else:
            self.status = NO_PHONE
        return None

    def _turned(self, adb: str, serial: str) -> bool:
        for what in (["input"], ["window", "displays"]):
            turned = parse_turned(_run([adb, "-s", serial, "shell", "dumpsys", *what, "|", "grep", "-E",
                                        _TURN_WORDS], timeout=8))
            if turned is not None:
                return turned
        return False

    def _start_watch(self, adb: str, serial: str) -> None:
        """One adb shell that looks at the phone's turn every WATCH_EVERY_S and says so: a turn is seen within
        a fifth of a second, so the old recording's turned pictures (squeezed, sideways, the phone's own turning
        animation) are held back from the start (PC 2026-11-26), and no adb is started for each look."""
        proc = self._watch_proc
        if proc is not None and proc.poll() is None:
            return
        loop = (f"while true; do dumpsys input | grep -E {_TURN_WORDS}; echo {WATCH_MARK}; "
                f"sleep {WATCH_EVERY_S}; done")
        try:
            proc = subprocess.Popen([adb, "-s", serial, "shell", loop], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW,
                                    text=True, errors="replace")
        except OSError:
            return
        self._watch_proc = proc
        threading.Thread(target=self._watch_run, args=(proc,), name=f"android-{self.id}-turn", daemon=True).start()

    def _watch_run(self, proc: subprocess.Popen) -> None:
        lines: list[str] = []
        try:
            for line in proc.stdout:
                if self._stop.is_set():
                    break
                if WATCH_MARK not in line:
                    lines.append(line)
                    continue
                turned = parse_turned("".join(lines))
                lines = []
                if turned is None:
                    continue  # this phone says it another way: looked at the old way (_turned)
                before = self._watched
                self._watched = (turned, time.monotonic())
                if before is not None and before[0] != turned:
                    self._look_now.set()
        except (OSError, ValueError):
            pass
        finally:
            _end(proc)

    def _command(self, adb: str, serial: str) -> tuple[list[str], bool] | None:
        screen = parse_size(_run([adb, "-s", serial, "shell", "wm", "size"]))
        if screen is None:
            return None
        watched = self._watched
        if watched is not None and time.monotonic() - watched[1] < WATCH_FRESH_S:
            turned = watched[0]  # the watcher's answer: no adb started to ask again
        else:
            turned = self._turned(adb, serial)
        w, h = record_size(screen, turned, int(self.settings.get("longest") or 1280))
        bitrate = max(1000, min(40_000, int(self.settings.get("bitrate_kbps") or 8000))) * 1000
        return [adb, "-s", serial, "exec-out", "screenrecord", "--output-format=h264", "--size", f"{w}x{h}",
                "--bit-rate", str(bitrate), "--time-limit", "180", "-"], turned

    def _iphone(self) -> str | None:
        """The iPhone this leaf shows (its name), when it shows one: asked for, or "" and one is plugged in."""
        if sys.platform != "darwin":
            return None
        want = str(self.settings.get("serial") or "")
        if want and not want.startswith(IPHONE):
            return None
        now = time.monotonic()
        if now < self._iphone_next:  # no iPhone a moment ago: AVFoundation isn't asked every turn
            names = self._iphones
        else:
            # Each look lists every Mac video device (most of a second's work): a leaf with no iPhone looked every
            # 2-5 s for good, 82 log lines in 12 min and ~6% more idle CPU (Maple, 0.6 build 4). Found: looked at
            # again soon; not found: less often, up to IPHONE_LOOK_MOST_S.
            names = self._iphones = [p["model"] for p in list_iphones(quiet=True)]
            self._iphone_misses = 0 if names else self._iphone_misses + 1
            self._iphone_next = now + (IPHONE_LOOK_S if names else min(
                IPHONE_LOOK_S * 2 ** min(self._iphone_misses, 6), IPHONE_LOOK_MOST_S))
        if want:
            return want[len(IPHONE):] if want[len(IPHONE):] in names else ""
        return names[0] if names else None

    def _run_iphone(self, name: str) -> None:
        """An iPhone's screen until it's unplugged or the leaf stops: macOS's pictures, made to fit Size."""
        from sprigcast.sources import avfoundation
        from sprigcast.sources.camera import camera_picture

        if not name:
            self.status = "that iPhone isn't connected: plug it in and unlock it"
            self._stop.wait(RETRY_S)
            return
        errors: list[str] = []
        container = avfoundation.open_camera(name, 0, 0, 60, errors)
        if container is None:
            self.status = "unlock the iPhone and tap Trust This Computer"
            log.info("%s: the iPhone's screen didn't open: %s", self.id, errors[:2])
            self._stop.wait(RETRY_S)
            return
        self.sound_note = "an iPhone's sound doesn't come over USB yet"
        with self._lock:
            mine = self._current + 1
        longest = int(self.settings.get("longest") or 1280)

        from sprigcast.core.frames import reformat

        came = [0]

        def frames():
            stream = container.streams.video[0]
            stream.codec_context.thread_count = 1
            # "Nothing yet" (EAGAIN, errno 35) between pictures isn't an unplugged iPhone: read straight through it
            # (it closed and reopened the screen every ~2.2 s for good and held the phone's USB link busy,
            # Hawthorn, 0.6 build 5).
            for packet in avfoundation.packets(container, stream, self._stop.is_set):
                if self._stop.is_set():
                    return
                for frame in packet.decode():
                    came[0] += 1
                    w, h = frame.width, frame.height
                    if max(w, h) > longest:
                        scale = longest / max(w, h)
                        frame = reformat(frame, width=max(2, round(w * scale / 2) * 2),
                                         height=max(2, round(h * scale / 2) * 2))
                    yield frame

        try:
            self._show(mine, frames(), camera_picture)
        except Exception as exc:  # noqa: BLE001 (unplugged mid-stream)
            if not self._stop.is_set():
                log.info("%s: the iPhone's screen stopped: %s", self.id, exc)
        finally:
            container.close()
        if not self._stop.is_set():
            self.status = "iPhone disconnected, retrying"
            # Opened but no picture: wait longer each time (up to IPHONE_REOPEN_MOST_S), so a screen that won't
            # give pictures isn't reopened every 2 s.
            self._iphone_empty = 0 if came[0] else self._iphone_empty + 1
            self._stop.wait(min(RETRY_S * 2 ** min(self._iphone_empty, 4), IPHONE_REOPEN_MOST_S))

    def _run(self) -> None:
        segment = failed = 0
        while not self._stop.is_set():
            iphone = self._iphone()
            if iphone is not None:  # a Mac's iPhone: no adb, no engine player
                self._run_iphone(iphone)
                continue
            if self._engine is None and not self._engine_refused and use_engine():
                self._engine_open()
            adb = self._adb()
            if adb is None:
                # A Mac without adb is most likely waiting for an iPhone: say that first (Maple, 0.6 build 4).
                self.status = NO_PHONE if sys.platform == "darwin" else "needs Android's USB tool (adb)"
                self._stop.wait(RETRY_S * 5)
                continue
            serial = self._phone(adb)
            made = self._command(adb, serial) if serial else None
            if made is None:
                self._stop.wait(RETRY_S)
                continue
            command, turned = made
            if not self.status.startswith("capturing"):
                # adb and the phone are there: the line said "needs Android's USB tool (adb)" from an earlier try
                # until a picture came, all along on a Mac whose phone was asleep (Bramble, build 41, 2026-12-04).
                self.status = "waiting for the phone's picture (is its screen on?)"
            self._where = (adb, serial)
            self._start_sound(adb, serial)
            segment = max(segment, self._current) + 1  # after an iPhone's, or a restart: newer than what showed
            mine = segment
            reader = threading.Thread(target=self._segment if self._engine is None else self._segment_engine,
                                      args=(mine, command), name=f"android-{self.id}-{mine}", daemon=True)
            reader.start()
            self._start_watch(adb, serial)
            began = looked = time.monotonic()
            while not self._stop.is_set() and reader.is_alive() and time.monotonic() - began < SEGMENT_S:
                asked = self._look_now.wait(0.25)
                self._look_now.clear()
                if self._engine is not None:
                    self._engine_look(mine)
                if self._current < mine and time.monotonic() - began > FIRST_PICTURE_S and not self._stop.is_set():
                    # The phone took the recording but never sent a picture: after nine turns in 18 s the leaf
                    # froze on its last picture with nothing in the log (user's Mac, Dew row 169). Said, then
                    # started again.
                    log.info("%s: no picture from the phone in %.0f s, starting its screen again", self.id,
                             FIRST_PICTURE_S)
                    with self._lock:
                        proc = self._procs.get(mine)
                    if proc is not None:
                        _end(proc)
                    failed += 1
                    self._stop.wait(min(RETRY_S * 2 ** min(failed, 4), 30.0))
                    break
                watched = self._watched
                fresh = watched is not None and time.monotonic() - watched[1] < WATCH_FRESH_S
                if fresh and watched[0] != turned and not self._stop.is_set():
                    log.info("%s: the phone turned to %s", self.id, "portrait" if turned else "landscape")
                    self._hold_from(mine)
                    break
                if (asked or (not fresh and time.monotonic() - looked >= TURN_CHECK_S)) and not self._stop.is_set():
                    looked = time.monotonic()
                    if self._turned(adb, serial) != turned:
                        log.info("%s: the phone turned to %s", self.id, "portrait" if turned else "landscape")
                        self._hold_from(mine)
                        break  # the next recording, in the new shape, takes over once its first picture is in
                    if asked:
                        self._hold, self._not_turned = None, mine  # only a dark picture: it shows again
                        self._engine_hold()
            if not reader.is_alive() and not self._stop.is_set():
                # It ended early (unplugged, the screen recorder refused): again soon, and later each time it
                # ends without a picture. One that never showed a picture went round with no wait at all: about
                # 160 "stopped" lines a minute on 26o (2026-11-26).
                failed = 0 if self._current == mine else failed + 1
                self._stop.wait(min(RETRY_S * 2 ** min(failed, 4), 30.0))

    def _segment(self, mine: int, command: list[str]) -> None:
        """One screenrecord: its pictures show from its first one on (the one before then ends)."""
        import av

        from sprigcast.sources.camera import camera_picture

        try:
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    creationflags=_NO_WINDOW, bufsize=0)
        except OSError as exc:
            self.status = f"couldn't start: {exc}"
            return
        with self._lock:
            self._procs[mine] = proc
        try:
            # Our own parser rather than av.open(): FFmpeg's h264 parser hands a picture out only once the next
            # one starts, and a still screen sends no next one (screenrecord sends a picture when the screen
            # changes): the leaf stayed on "starting" for minutes (PC 2026-11-26). Here, once adb has sent
            # nothing for IDLE_S, the parser is flushed and the picture it holds shows.
            quiet_damaged()
            codec = av.CodecContext.create("h264", "r")
            codec.thread_count = 1
            try:  # each picture out of the decoder as soon as it's in
                from av.codec.context import Flags

                codec.flags |= Flags.low_delay
            except (ImportError, AttributeError, TypeError, ValueError):
                pass
            chunks: queue.Queue = queue.Queue(maxsize=256)
            threading.Thread(target=_read_into, args=(proc.stdout, chunks, proc), name=f"android-{self.id}-read",
                             daemon=True).start()
            held = ended = False
            damaged = [0]
            # The stream is cut into pictures by a context of its own, made afresh after each flush. SprigCast crashed
            # in the parser (a segmentation fault in codec.parse, the user's Mac, build 34, report SC-SEPVHW) with
            # parsing carrying on after a still screen's flush, on the decoder's own context. Now that context only
            # decodes, and no parser carries on after a flush.
            splitter = _splitter()
            while not ended and not self._stop.is_set():
                try:
                    data = chunks.get(timeout=IDLE_S)
                except queue.Empty:
                    if not held:
                        continue
                    data = None
                ended = data is _EOF
                flush = data is None or ended
                packets = splitter.parse(None if flush else data)
                if flush and not ended:
                    splitter = _splitter()  # the next picture starts clean
                held = not flush
                if self._show(mine, self._decoded(codec, packets, damaged), camera_picture):
                    break
        except Exception as exc:  # noqa: BLE001 (unplugged mid-stream, a phone that can't record: tried again)
            if not self._stop.is_set():
                log.info("%s: the phone's screen stopped: %s", self.id, exc)
        finally:
            _end(proc)
            with self._lock:
                self._procs.pop(mine, None)

    def _decoded(self, codec, packets, damaged: list[int]):
        """The pictures in these packets. A damaged one is skipped (the decoder picks up again at the next whole
        picture) instead of ending the recording; only a run of them with nothing good between ends it."""
        import av

        bad = av.InvalidDataError
        for packet in packets:
            try:
                frames = codec.decode(packet)
            except bad:
                damaged[0] += 1
                if damaged[0] == 1:
                    log.info("%s: a damaged picture from the phone was skipped", self.id)
                if damaged[0] >= DAMAGED_MOST:
                    raise
                continue
            if frames:
                damaged[0] = min(damaged[0], 1)  # (logged once per recording)
            yield from frames

    def _hold_from(self, mine: int) -> None:
        """The phone turned under recording `mine`: its pictures (squeezed or boxed in the old shape) don't show,
        and those still waiting their SHOW_AFTER_S are taken back (they were sent while the phone was turning);
        the last good one stays until the next recording's first picture, so the turn is one clean cut."""
        with self._lock:
            self._waiting = [w for w in self._waiting if w[1] > mine]
        if self._hold != mine:
            self._hold, self._hold_at = mine, time.monotonic()
        self._engine_hold()

    def _release(self) -> None:
        """Pictures whose SHOW_AFTER_S has passed: the newest of them shows."""
        due = time.monotonic() - SHOW_AFTER_S
        with self._lock:
            n = 0
            while n < len(self._waiting) and self._waiting[n][0] <= due:
                n += 1
            if not n:
                return
            _at, _mine, picture, order, size = self._waiting[n - 1]
            del self._waiting[:n]
        self._size = size
        self._frames.put((picture, order))

    def _held(self, mine: int, frame) -> bool:
        if self._hold == mine and time.monotonic() - self._hold_at < HOLD_MOST_S:
            return True
        if self._not_turned == mine or self._hold == mine:  # held too long (no next recording): show it anyway
            return False
        try:
            plane = frame.planes[0]
            y = np.frombuffer(plane, np.uint8).reshape(frame.height, plane.line_size)[:, :frame.width]
            looks_turned = boxed(y)
        except (ValueError, TypeError):
            looks_turned = False
        if looks_turned:
            self._hold_from(mine)
            self._look_now.set()
        return looks_turned

    def _show(self, mine: int, frames, camera_picture) -> bool:
        """Show these pictures; True when a newer recording has taken over (this one ends)."""
        for frame in frames:
            if self._stop.is_set():
                return True
            with self._lock:
                if self._current < mine:  # the newest one's first picture: it takes over
                    old = [p for n, p in self._procs.items() if n < mine]
                    self._current = mine
                else:
                    old = []
                behind = self._current > mine
            for p in old:
                _end(p)
            if behind:
                return True
            if self._held(mine, frame):
                continue
            picture, order, size = self._picture(frame, camera_picture)
            note = self.sound_note if sound_on(self.settings) else ""
            self.status = f"capturing {size[0]}x{size[1]}" + (f"; no phone sound: {note}" if note else "")
            with self._lock:
                now = time.monotonic()
                self._waiting.append((now, mine, picture, order, size))
                while self._waiting[0][0] < now - 1.0:  # nobody taking them: never more than a second's worth
                    del self._waiting[0]
        return False

    def _picture(self, frame, camera_picture):
        """The picture for the graphics card, without the phone's own black bars when Trim is on: packed straight
        from the decoder's planes in one copy (cut to a new frame first, it was four whole-picture copies a
        picture: crop_yuv was what the phone's thread was busy with on a tester's 4 GB PC, 2026-11-27)."""
        edges = self._trim_edges(frame) if self.settings.get("trim", True) else None
        if edges is not None and any(edges):
            from sprigcast.sources.media import pack_i420

            try:
                packed = pack_i420(frame, (frame.width, frame.height), crop=edges)
            except (ValueError, TypeError):
                packed = None
            if packed is not None:
                return packed[0], packed[1], (packed[0].shape[1], packed[0].shape[0] * 2 // 3)
            try:
                frame = crop_yuv(frame, *edges)
            except (ValueError, TypeError) as exc:
                log.info("%s: couldn't trim the picture: %s", self.id, exc)
                self._trim = ((frame.width, frame.height), (0, 0, 0, 0))
        return camera_picture(frame, None)

    def _trimmed(self, frame):
        """The picture as a frame without the black bars (kept for checks; _picture is what shows)."""
        edges = self._trim_edges(frame)
        if edges is None or not any(edges):
            return frame
        try:
            return crop_yuv(frame, *edges)
        except (ValueError, TypeError) as exc:
            log.info("%s: couldn't trim the picture: %s", self.id, exc)
            self._trim = ((frame.width, frame.height), (0, 0, 0, 0))
            return frame

    def _trim_edges(self, frame) -> tuple[int, int, int, int] | None:
        """The black bars the phone draws itself (in landscape, the strip beside the camera cutout: PC
        2026-11-26), as (left, top, right, bottom), or None. Looked at once a second; a change is used once seen
        TRIM_SURE times running, so a dark moment in a game doesn't trim it."""
        def measure():
            try:
                plane = frame.planes[0]
                y = np.frombuffer(plane, np.uint8).reshape(frame.height, plane.line_size)[:, :frame.width]
                return black_edges(y)
            except (ValueError, TypeError):
                return (0, 0, 0, 0)

        return self._trim_for((frame.width, frame.height), measure)

    def _trim_for(self, dims: tuple[int, int], measure) -> tuple[int, int, int, int] | None:
        """_trim_edges for a picture of this size; measure() gives its black edges when it's time to look."""
        now = time.monotonic()
        if self._trim is not None and self._trim[0] != dims:  # turned: this shape's trim, if it had one
            self._trims[self._trim[0]] = self._trim[1]
            self._trim = (dims, self._trims[dims]) if dims in self._trims else None
            self._trim_at = 0.0  # and look at the new shape now, not up to a second later
        elif self._trim is None and dims in self._trims:
            self._trim = (dims, self._trims[dims])
        every = TRIM_EVERY_S if self._trim is not None else TRIM_EVERY_S / 3  # a new shape settles sooner
        if now - self._trim_at >= every:
            self._trim_at = now
            edges = measure()
            seen = (dims, edges)
            self._trim_count = self._trim_count + 1 if seen == self._trim_seen else 1
            self._trim_seen = seen
            if self._trim_count >= TRIM_SURE and seen != self._trim:
                self._trim = seen
                self._trims[dims] = edges
                log.info("%s: black edges trimmed: %s", self.id, edges)
        if self._trim is None or self._trim[0] != dims:
            return None
        return self._trim[1]

    # The engine's player (SPRIGCAST_ENGINE=native) -------------------------------------------------
    #
    # adb's bytes go to the engine's player over a socket on this PC (it opens "tcp://127.0.0.1:port" as H.264),
    # cut into whole pictures with a delimiter after each, so each shows as it comes. Recordings in the same shape
    # follow each other on one connection: the picture carries on. A turned phone's next recording goes to a
    # freshly opened player (another shape, and the pictures still waiting their SHOW_AFTER_S are let go); the
    # picture on screen stays until its first one.

    @property
    def engine_player(self):
        """The engine's player decoding this phone (with the native engine): render/engine.py hands it over, and
        the render thread then only calls :meth:`engine_tick`."""
        engine = self._engine
        return engine.player if engine is not None and engine.shape is not None else None

    def engine_tick(self) -> None:
        """Render thread, on a tick the engine showed the picture itself: nothing to do."""

    def _engine_open(self) -> None:
        try:
            player = sprigcore.MediaPlayer(playing=True)
        except (sprigcore.NativeError, OSError) as exc:
            log.info("%s: the engine can't decode the phone's screen (%s); Python does", self.id, exc)
            self._engine_refused = True
            return
        try:
            player.set_picture("", (0, 0))
            player.set_delay(SHOW_AFTER_S)
            player.set_look(DARK)
        except sprigcore.NativeError as exc:
            player.close()
            log.info("%s: the engine can't decode the phone's screen (%s); Python does", self.id, exc)
            self._engine_refused = True
            return
        self._engine = _Engine(player)
        log.info("%s: the engine decodes the phone's screen", self.id)

    def _engine_refuse(self, why: str) -> None:
        if self._stop.is_set():
            return  # being stopped: stop() lets the player go, and the next start tries it again
        if not self._engine_refused:
            log.warning("%s: the engine's player %s; Python decodes the phone's screen", self.id, why)
        self._engine_refused = True
        engine, self._engine = self._engine, None
        if engine is not None:
            engine.close()

    def _engine_hold(self) -> None:
        """The engine's player holds its pictures back while the recording showing is held (_hold_from)."""
        engine = self._engine
        if engine is None:
            return
        held = self._hold is not None and self._hold == self._current and (
            time.monotonic() - self._hold_at < HOLD_MOST_S)
        if held != engine.held:
            engine.held = held
            try:
                engine.player.set_hold(held)
            except sprigcore.NativeError:
                pass

    def _engine_look(self, mine: int) -> None:
        """A few times a second: what the engine's player says (its size, a fault), and its look at the newest
        picture: boxed (the phone turned under this recording) and the black bars to trim."""
        engine = self._engine
        if engine is None:
            return
        try:
            info = engine.player.info()
            look = engine.player.look()
        except sprigcore.NativeError:
            return
        if info.faulted:
            self._engine_refuse("faulted")
            self._end_all()
            return
        if info.status_text == "ok" and info.width > 0 and self._current == mine:
            self._size = (info.width, info.height)
            note = self.sound_note if sound_on(self.settings) else ""
            self.status = f"capturing {info.width}x{info.height}" + (f"; no phone sound: {note}" if note else "")
        self._engine_hold()  # (held too long with no next recording: it shows again)
        if look.serial == engine.looked or look.width <= 0 or self._current != mine:
            return
        engine.looked = look.serial
        if self._hold != mine and self._not_turned != mine and look_boxed(look):
            self._hold_from(mine)
            self._look_now.set()
        edges = None
        if self.settings.get("trim", True):
            edges = self._trim_for((int(look.width), int(look.height)), lambda: look_edges(look))
        self._engine_crop(engine, edges or (0, 0, 0, 0))

    def _engine_crop(self, engine: _Engine, edges: tuple[int, int, int, int]) -> None:
        if edges != engine.crop:
            engine.crop = edges
            try:
                engine.player.set_crop(*edges)
            except sprigcore.NativeError:
                pass

    def _engine_take(self, engine: _Engine, mine: int, shape: tuple[int, int]) -> bool:
        """Recording `mine` has its first picture: it takes over (engine.lock held). False when the engine's
        player didn't connect."""
        with self._lock:
            old = [p for n, p in self._procs.items() if n < mine]
            turned = self._hold is not None and self._hold == self._current
            self._current = mine
        for p in old:
            _end(p)
        if engine.conn is not None and engine.shape == shape and not turned:
            self._engine_hold()
            return True  # the same shape: it carries on where the one before stopped
        server = socket.socket()
        before = (engine.conn, engine.server)
        try:
            server.bind(("127.0.0.1", 0))
            server.listen(2)
            server.settimeout(ENGINE_ACCEPT_S)
            trim = self._trims.get(shape) if self.settings.get("trim", True) else None
            self._engine_crop(engine, trim or (0, 0, 0, 0))  # this shape's trim from its first picture
            engine.player.set_device("h264", [(f"tcp://127.0.0.1:{server.getsockname()[1]}", ENGINE_OPTIONS)])
            engine.held = False
            engine.player.set_hold(False)
            # The player has moved on: its reader of the recording before, waiting on that socket, ends without a
            # word once it closes (and only then opens the new one).
            for s in before:
                if s is not None:
                    s.close()
            before = ()
            engine.conn = engine.server = None
            conn, _addr = server.accept()
            conn.settimeout(ENGINE_SEND_S)
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except (OSError, sprigcore.NativeError) as exc:
            server.close()
            engine.conn = engine.server = None
            for s in before:
                if s is not None:
                    s.close()
            self._engine_refuse(f"didn't take the phone's screen ({exc})")
            return False
        engine.conn, engine.server, engine.shape = conn, server, shape
        return True

    def _segment_engine(self, mine: int, command: list[str]) -> None:
        """One screenrecord, passed on to the engine's player: it takes over at its first whole picture."""
        engine = self._engine
        if engine is None:
            return
        try:
            w, h = (int(v) for v in command[command.index("--size") + 1].split("x"))
        except (ValueError, IndexError):
            w = h = 0
        try:
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    creationflags=_NO_WINDOW, bufsize=0)
        except OSError as exc:
            self.status = f"couldn't start: {exc}"
            return
        with self._lock:
            self._procs[mine] = proc
        try:
            pictures = Pictures()
            chunks: queue.Queue = queue.Queue(maxsize=256)
            threading.Thread(target=_read_into, args=(proc.stdout, chunks, proc), name=f"android-{self.id}-read",
                             daemon=True).start()
            ended = False
            while not ended and not self._stop.is_set():
                try:
                    data = chunks.get(timeout=IDLE_S)
                except queue.Empty:
                    data = None
                ended = data is _EOF
                if data is None or ended:  # adb is quiet: the picture held is whole
                    whole = pictures.rest() if pictures.open else b""
                else:
                    whole = pictures.feed(data)
                if not whole:
                    continue
                with engine.lock:
                    if self._current > mine or self._engine is not engine:
                        break  # a newer recording has taken over
                    if self._current < mine and not self._engine_take(engine, mine, (w, h)):
                        break
                    conn = engine.conn
                    try:
                        if conn is None:
                            raise OSError("not connected")
                        conn.sendall(whole + AUD)
                    except OSError as exc:
                        # The player let go (it opens again by itself in 2 s): the next recording starts on a
                        # whole picture with a freshly opened player.
                        engine.conn = None
                        if not self._stop.is_set():
                            log.info("%s: the engine's player stopped taking the phone's screen: %s", self.id, exc)
                        break
        except Exception as exc:  # noqa: BLE001 (unplugged mid-stream, a phone that can't record: tried again)
            if not self._stop.is_set():
                log.info("%s: the phone's screen stopped: %s", self.id, exc)
        finally:
            _end(proc)
            with self._lock:
                self._procs.pop(mine, None)

    def _end_all(self) -> None:
        with self._lock:
            procs = list(self._procs.values())
        for p in procs:
            _end(p)


_EOF = b""


def _splitter():
    """A context only for cutting adb's H.264 into pictures (CodecContext.parse), never opened to decode."""
    import av

    return av.CodecContext.create("h264", "r")


class DamagedQuiet(logging.Filter):
    """FFmpeg's own lines about a damaged picture ("error while decoding MB", "No start code is found", four
    ERROR lines for one skipped picture in a tester's log, 2026-11-27) are kept out of the log: the leaf says once,
    in plain words, that a damaged picture was skipped."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Only the phone's own decoding (its threads are named android-...): a video file's or camera's stay.
        return not (record.levelno >= logging.WARNING and threading.current_thread().name.startswith("android-"))


def quiet_damaged() -> None:
    logger = logging.getLogger("libav.h264")
    if not any(isinstance(f, DamagedQuiet) for f in logger.filters):
        logger.addFilter(DamagedQuiet())


def _read_into(pipe, chunks: queue.Queue, proc: subprocess.Popen | None = None) -> None:
    """adb's output into `chunks` as it comes, then _EOF. Once adb has ended and nobody takes what's queued (its
    recording was over) the thread ends: three of them were left waiting on a full queue after a tester's stream
    (2026-11-27)."""
    def put(data) -> bool:
        while True:
            try:
                chunks.put(data, timeout=0.5)
                return True
            except queue.Full:
                if proc is None or proc.poll() is not None:
                    return False

    try:
        while True:
            data = pipe.read(65536)
            if not data or not put(data):
                break
    except (OSError, ValueError):
        pass
    finally:
        put(_EOF)


def _end(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass
