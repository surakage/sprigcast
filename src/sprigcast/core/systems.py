"""What SprigCast needs to know about itself on Linux and macOS.

On both it runs on the Python engine. Parts that talk to Windows (sound devices, screen capture, graphics card
encoders, the virtual camera) get their own versions phase by phase; until then each says so in the same words,
from here. Nothing in this file changes what SprigCast does on Windows.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

# Not built yet off Windows, in the words a source's status and the start-up line use. Taken out as each lands.
# Sound (mics, desktop, one app) and graphics-chip encoders are in on both (2026-11-29).
NOT_YET = ("Screen, window and game capture", "Virtual camera")

# What the streamer calls this computer, in anything SprigCast says (user 2026-12-18: every message in the right
# words for Linux, Mac or PC; Maple: "Your PC is busy" and "499 PC hitches" on a Mac). Linux says "computer", the
# same word as core.lang.machine_words.
MACHINE = "PC" if sys.platform == "win32" else "Mac" if sys.platform == "darwin" else "computer"

NO_KEY_STORE = ("No password store was found on this PC. Install GNOME Keyring or KWallet, sign in to your "
                "desktop again, and SprigCast can save stream keys safely.")


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def is_windows() -> bool:
    return sys.platform == "win32"


def on_windows(windows: str, elsewhere: str) -> str:
    """The words for this system: Settings said "Windows" on Linux in five places (Ubuntu test PC, row 87)."""
    return windows if is_windows() else elsewhere


def default_device_label(kind: str = "") -> str:
    """The first sound in a list. A Mac's desktop sound is the whole Mac's sound (mac_desktop_sound), not a device
    to follow: "Default (follows the system)" read as an empty, unpickable list there (row 136, build 31)."""
    if kind == "audio_output" and is_mac():
        return "Mac sound (all apps)"
    return on_windows("Default (follows Windows)", "Default (follows the system)")


def has(feature: str) -> bool:
    """Whether this system has a feature that isn't on every system yet. Each system shows only what works there
    (user 2026-11-29): a feature that isn't here is hidden, never shown as "not available"."""
    windows_only = {"virtual_camera", "screen_capture", "game_capture", "process_priority", "enhanced_broadcasting",
                    "camera_controls"}
    if sys.platform == "win32" or feature not in windows_only:
        return True
    if feature == "enhanced_broadcasting" and is_mac():  # Twitch takes Macs with an Apple chip (enhanced.mac_offer)
        from sprigcast.output import enhanced

        return enhanced.mac_offer() == ""
    if feature == "virtual_camera" and is_linux():  # v4l2loopback (output/linux_camera.py)
        return True
    if feature == "camera_controls" and is_linux():  # V4L2's pan, tilt and zoom (sources/camera_control.py)
        return True
    if feature == "camera_controls" and is_mac():  # a plugged-in USB webcam's, through SprigCast's helper in the app
        from sprigcast.sources import camera_control

        return camera_control.mac_helper_path() is not None
    if feature == "virtual_camera" and is_mac():  # a camera extension in the app (output/mac_camera.py)
        from sprigcast.output import mac_camera

        return mac_camera.bundled()
    if feature == "screen_capture" and is_linux():  # X11's own screen grab, or Wayland's screen-sharing portal
        from sprigcast.sources import wayland_screen, x11_enum

        return wayland_screen.supported() if wayland_screen.session() else x11_enum.supported()
    if feature == "screen_capture" and is_mac():  # ScreenCaptureKit, through SprigCast's helper in the app
        from sprigcast.sources import mac_screen

        return mac_screen.supported()
    return False


def runs_here(made_for) -> bool:
    """Whether a plugin made for `made_for` (its "systems" header: "win32", "darwin", "linux") runs here.
    No list means every system."""
    return not made_for or any(sys.platform.startswith(str(s)) for s in made_for)


def is_mac() -> bool:
    return sys.platform == "darwin"


def name() -> str:
    """This system as people call it: "Linux", "macOS" or "Windows"."""
    return "Linux" if is_linux() else "macOS" if is_mac() else "Windows"


def not_yet(what: str) -> str:
    """A source's status when its Linux or macOS version isn't built yet."""
    return f"unavailable: {what} isn't on {name()} yet"


def state_dir() -> Path:
    """Linux: where logs and other files SprigCast writes for itself go: $XDG_STATE_HOME/SprigCast, which is
    ~/.local/state/SprigCast unless the desktop says otherwise. (Documents isn't a given on Linux.)"""
    base = os.environ.get("XDG_STATE_HOME", "").strip()
    root = Path(base) if base and Path(base).is_absolute() else Path.home() / ".local" / "state"
    return root / "SprigCast"


def log_dir() -> Path | None:
    """Where logs go on Linux and macOS, or None on Windows (Documents\\SprigCast\\Logs, as ever).
    macOS: ~/Library/Logs/SprigCast, where Console looks and no permission question is asked (Documents asks)."""
    if is_linux():
        return state_dir() / "Logs"
    if is_mac():
        return Path.home() / "Library" / "Logs" / "SprigCast"
    return None


def start_line() -> str:
    """One line for the log at start, so a report from a Linux PC or a Mac says what to expect."""
    left = list(NOT_YET)
    if has("screen_capture"):  # screens and windows are in (X11, Wayland, ScreenCaptureKit); a game's own capture isn't
        left = ["Game capture" if item == "Screen, window and game capture" else item for item in left]
    if has("virtual_camera"):  # Mac camera extension / Linux v4l2loopback: the line said "not built yet" and then
        left = [item for item in left if item != "Virtual camera"]  # "virtual camera on" (V1 build 7; Linux 2026-12-06)
    if not left:
        return f"{name()}: everything is built here"
    return f"{name()}: not built yet here: " + "; ".join(sorted(left))


def mend_general_settings(settings=None) -> int:
    """Linux: give the "general" settings back their name, once at start. Returns how many were mended.

    Qt keeps settings in an .ini file there, where a group called "general" is written as [%General] and read
    back as "General": every general/ setting (theme, tray, "the optimizer was offered") was saved and then
    never found again, so the first-start wizard opened at every start (sim PC, 2026-11-28). Renamed here in
    memory, they read as general/ for this run and are written the same way again when SprigCast saves.
    Windows (the registry) and macOS (a property list) keep the name as it is."""
    if not is_linux():
        return 0
    from PySide6.QtCore import QSettings

    q = settings or QSettings()
    found = [key for key in q.allKeys() if key.startswith("General/")]
    for key in found:
        value = q.value(key)
        q.remove(key)
        q.setValue("general/" + key[len("General/"):], value)
    return len(found)


_general_watch = None  # the QFileSystemWatcher keep_general_mended() made (one a run)


def keep_general_mended(settings=None) -> bool:
    """Linux: mend the "general" settings again whenever the settings file is written by another program.

    mend_general_settings() renames them in memory only. When another program writes the file (the settings copy
    made aside 30 s in stamps it; a helper may too), Qt reads the file again at its next save, and every general/
    setting was "General" again: Settings showed Dark while the app was Light and saved Dark back, the restart note
    showed with nothing changed, and Optimize came back (Dew's V1 check rows 2-3, Ubuntu, 2026-12-03). Each time
    the file changes, read it again now and give the names back. True when the watch was set up."""
    global _general_watch
    if not is_linux() or _general_watch is not None:
        return False
    from PySide6.QtCore import QFileSystemWatcher, QSettings

    q = settings or QSettings()
    path = q.fileName()
    if not path:
        return False
    watch = QFileSystemWatcher()

    def changed(_path: str = "") -> None:
        q.sync()  # read what the other program wrote (and write anything of ours still waiting)
        if mend_general_settings(q):
            q.sync()
        if path not in watch.files() and Path(path).exists():  # saved by replacing the file: watch the new one
            watch.addPath(path)

    watch.fileChanged.connect(changed)
    if Path(path).exists():
        watch.addPath(path)
    else:
        watch.directoryChanged.connect(lambda _d: changed())
        watch.addPath(str(Path(path).parent))
    _general_watch = (watch, changed)
    return True


def private_settings(folder: Path | None = None) -> bool:
    """Linux and macOS: only this user may read SprigCast's settings folder, which holds the Control API password
    and paired apps' keys (control/secret_store.py). True when it was (or already is) so."""
    if not (is_linux() or is_mac()):
        return False
    import os

    try:
        if folder is None:
            from PySide6.QtCore import QSettings

            folder = Path(QSettings().fileName()).parent
        folder.mkdir(parents=True, exist_ok=True)
        if folder.stat().st_mode & 0o077:
            os.chmod(folder, 0o700)
        return True
    except OSError as exc:
        import logging

        logging.getLogger(__name__).warning("settings folder %s couldn't be made private: %s", folder, exc)
        return False


# NSActivityUserInitiated (with idle system sleep allowed: a stream keeps the Mac awake on its own, see core/awake)
# | NSActivityLatencyCritical. Without it macOS's App Nap and timer coalescing hold a background or battery-powered
# app's timers back, and the render ticks come late (the user's 2018 MacBook Pro showed "Struggling" at a 3.9 ms
# render time, 2026-11-29). OBS asks for the same on a Mac.
_MAC_ACTIVITY = (0x00FFFFFF & ~(1 << 20)) | 0xFF00000000
_mac_activity = None  # macOS hands back a token: the request lasts while it's held


def stay_on_time_on_mac(platform: str | None = None) -> bool:
    """Ask macOS not to nap or delay SprigCast. True when asked (a Mac), False elsewhere or if it couldn't."""
    global _mac_activity
    if (platform or sys.platform) != "darwin" or _mac_activity is not None:
        return False
    try:
        import ctypes
        import ctypes.util

        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        ctypes.cdll.LoadLibrary(ctypes.util.find_library("Foundation"))
        objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
        send_activity = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64,
                                         ctypes.c_void_p)(("objc_msgSend", objc))
        string = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p)(
            ("objc_msgSend", objc))
        info = send(objc.objc_getClass(b"NSProcessInfo"), objc.sel_registerName(b"processInfo"))
        reason = string(objc.objc_getClass(b"NSString"), objc.sel_registerName(b"stringWithUTF8String:"),
                        b"Streaming and recording")
        token = send_activity(info, objc.sel_registerName(b"beginActivityWithOptions:reason:"), _MAC_ACTIVITY, reason)
        if not token:
            return False
        send(token, objc.sel_registerName(b"retain"))
        _mac_activity = token
        log.info("macOS: asked not to nap or delay SprigCast")
        return True
    except Exception as exc:  # noqa: BLE001 (only timing: SprigCast runs without it)
        log.warning("macOS: couldn't ask not to nap: %s", exc)
        return False


def spare_a_core(environ=None, cores: int | None = None) -> str | None:
    """Linux without a graphics driver: Mesa draws on the CPU with one thread per core, and the window's own
    thread then waits its turn behind them. After Get started the window didn't answer for 5.7 s while one
    frame took 930 ms to draw, and the desktop offered to force quit SprigCast (sim PC, 2026-11-28). Mesa is
    asked to leave one core free (LP_NUM_THREADS; read when drawing starts, ignored by real graphics drivers).
    A value already set is left alone. Returns what was set, or None."""
    import os

    env = os.environ if environ is None else environ
    if not is_linux() or env.get("LP_NUM_THREADS"):
        return None
    cores = cores if cores is not None else (os.cpu_count() or 1)
    if cores < 2:
        return None
    env["LP_NUM_THREADS"] = str(cores - 1)
    return env["LP_NUM_THREADS"]


# The least room the main window needs on a screen, frame and title bar included (its narrow layout:
# app/build_stage.py and app/live_stage.py set_narrow), in the screen's own scaled pixels. Measured on Windows:
# with its fonts the window is 731 tall inside, 32 below the screen's top, with 8 of frame under it. (700 was
# guessed from a test without Windows' fonts: at 1366x768 the status bar sat behind the taskbar; 2026-11-28.)
WINDOW_NEEDS = (1024, 772)
SMALLEST_DRAWN = 0.9  # never drawn smaller than this share of the screen's real pixels: text must stay readable


def fit_scale(work: tuple[float, float], scale: float, needs: tuple[int, int] = WINDOW_NEEDS) -> float | None:
    """How much smaller SprigCast draws itself so its window fits a small screen, or None to leave it alone.
    work: the screen's free area as the scaled pixels Windows gives the app; scale: the screen's scaling (1.25
    for 125%).

    A 1366x768 laptop at 125% has 1093x574 of those, too short for the window, though the screen itself has the
    pixels (user 2026-11-28: "shrink on 125% laptops"). A 768-high screen at 100% has 728 free and the window
    needs 772, so there it is drawn a little under real size (0.94), never under SMALLEST_DRAWN of it."""
    if scale <= 0 or work[0] <= 0 or work[1] <= 0:
        return None
    grow = grow_scale(work, scale)
    if grow is not None:
        return grow
    wanted = min(1.0, work[0] / needs[0], work[1] / needs[1])
    wanted = max(wanted, SMALLEST_DRAWN / scale)
    return None if wanted >= 0.995 else round(wanted, 3)


# A big screen left at 100% (a 1440p or 4K monitor) drew SprigCast "horribly small": past this room it is drawn
# larger, as if the screen were COMFORT_ROOM across, in steps of GROW_STEP (user 2026-12-03: "adjust to the size so
# its not horribly small or ridiculously big"). A scaling the person picked themselves (125%, 150%...) is theirs.
COMFORT_ROOM = (1920, 1040)
GROW_FROM = 1.2  # only once it would be at least this much larger: a 1920x1200 screen stays as it is
GROW_MOST = 2.0
GROW_STEP = 0.05


def grow_scale(work: tuple[float, float], scale: float) -> float | None:
    """How much larger SprigCast draws itself on a big screen at 100%, or None to leave it alone."""
    if scale > 1.0 or work[0] <= 0 or work[1] <= 0:
        return None
    wanted = min(work[0] / COMFORT_ROOM[0], work[1] / COMFORT_ROOM[1], GROW_MOST)
    if wanted < GROW_FROM:
        return None
    return round(int(wanted / GROW_STEP) * GROW_STEP, 2)  # whole steps, rounded down: never past the screen


def _windows_screen() -> tuple[tuple[float, float], float] | None:
    """The main screen's free area and scaling as fit_scale wants them (Windows), or None when unknown."""
    import ctypes
    from ctypes import wintypes

    try:
        user32 = ctypes.windll.user32
        dpi = float(user32.GetDpiForSystem()) / 96.0  # 1.0 while this process isn't scaling-aware yet
        rect = wintypes.RECT()
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
            return None
        across = float(user32.GetSystemMetrics(0))  # SM_CXSCREEN, in the same pixels as the work area
        hdc = user32.GetDC(None)
        try:
            real = float(ctypes.windll.gdi32.GetDeviceCaps(hdc, 118)) or across  # DESKTOPHORZRES: the real pixels
        finally:
            user32.ReleaseDC(None, hdc)
        if dpi <= 0 or across <= 0:
            return None
        scale = real / (across / dpi)  # the screen's real pixels over the scaled ones
        return ((rect.right - rect.left) / dpi, (rect.bottom - rect.top) / dpi), scale
    except (AttributeError, OSError, ValueError):
        return None


def shrink_to_fit(environ=None, screen=None, platform: str | None = None) -> str | None:
    """Before the app is made: on a small screen set to a large text size, ask Qt to draw SprigCast smaller so the
    whole window fits, and on a big screen left at 100% larger so it isn't tiny (QT_SCALE_FACTOR; a value already set is left alone). Returns what was set, or None."""
    import os
    import sys

    env = os.environ if environ is None else environ
    if (platform or sys.platform) != "win32" or env.get("QT_SCALE_FACTOR"):
        return None
    screen = screen if screen is not None else _windows_screen()
    if screen is None:
        return None
    factor = fit_scale(*screen)
    if factor is None:
        return None
    env["QT_SCALE_FACTOR"] = f"{factor:g}"
    return env["QT_SCALE_FACTOR"]


DESKTOP_BARS = (70, 32)  # GNOME's dock and top bar at their usual sizes, in scaled pixels
# Linux's fonts (Ubuntu Sans, Cantarell at 11 pt) set the same words wider than Windows' Segoe UI at 9 pt: the
# Live window's narrow layout is 1,035 to 1,058 across there (English, French, Spanish), measured 2026-11-29.
LINUX_WINDOW_NEEDS = (1060, WINDOW_NEEDS[1])


def shrink_after_start(screen, environ=None, platform: str | None = None) -> str | None:
    """Linux and macOS: the same fit as shrink_to_fit, asked of the screen Qt found (there is no way to ask
    before the app is made, as Windows allows). `screen` is the app's main QScreen. Returns the QT_SCALE_FACTOR
    that was set, or None; when it returns one the caller makes the app again, which is when Qt reads it.
    A 1920x1080 screen at 150% or 200% on GNOME gave SprigCast 1280x720 or 960x540 and its window ran off
    every edge, with Go live and the first-start buttons out of reach (Ubuntu test PC, 2026-11-28)."""
    import os
    import sys

    env = os.environ if environ is None else environ
    if (platform or sys.platform) == "win32" or env.get("QT_SCALE_FACTOR") or screen is None:
        return None
    try:
        area, whole = screen.availableGeometry(), screen.geometry()
        free = (float(area.width()), float(area.height()))
        needs = WINDOW_NEEDS
        if (platform or sys.platform).startswith("linux"):
            # Wayland doesn't always say what the desktop's own bars take: allow for GNOME's dock and top bar,
            # each on its own. (1024x768: the window was cut beside the dock with 958 free across; Ubuntu test PC,
            # 2026-11-28. Build 23 there: the top bar was counted, so the dock's allowance was skipped and the
            # window stayed 60 px too wide.)
            free = (free[0] - DESKTOP_BARS[0] if free[0] == float(whole.width()) else free[0],
                    free[1] - DESKTOP_BARS[1] if free[1] == float(whole.height()) else free[1])
            needs = LINUX_WINDOW_NEEDS
        factor = fit_scale(free, float(screen.devicePixelRatio()), needs)
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    if factor is None:
        return None
    env["QT_SCALE_FACTOR"] = f"{factor:g}"
    return env["QT_SCALE_FACTOR"]


def usable_threads() -> int:
    """The CPU threads SprigCast may run on: fewer than the PC has when it was started pinned to some (start
    /affinity, taskset, a container's limit). Optimize planned for all 4 of a runner pinned to 2 (Dew row 182)."""
    import os

    try:
        return max(1, len(os.sched_getaffinity(0)))  # Linux
    except (AttributeError, OSError):
        pass
    try:
        import psutil

        return max(1, len(psutil.Process().cpu_affinity()))  # Windows
    except Exception:  # noqa: BLE001 (no psutil, or a Mac: no affinity there)
        return os.cpu_count() or 1
