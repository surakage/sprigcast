"""Entry point: `uv run sprigcast` (and the installed app) starts here, in run().

run() sets up logging and crash reports, picks the engine (native or Python) and the graphics card, loads the
garden, builds MainWindow (main_window.py) and runs Qt's event loop until the window closes.
"""

from __future__ import annotations

import faulthandler
import logging
import os
import sys
import threading
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QStandardPaths, Qt
from PySide6.QtWidgets import QApplication

from sprigcast.core import pyside_reads

pyside_reads.skip()  # before the rest is imported: one file read per module, not two

from sprigcast import __version__
from sprigcast.app.restart import relaunch, restart_command  # noqa: F401 (restart_command: tests)
from sprigcast.core.scene import SceneCollection
from sprigcast.core.lang import tr


def config_dir() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    return Path(base)


SET_ASIDE: list[Path] = []  # garden files load_collection couldn't read and moved aside (this run)
RESTORED: list[Path] = []  # the backup copy it opened instead, if any (this run)


def _from_backup(path: Path) -> SceneCollection | None:
    """The newest backup of this garden that can be read (core/backups.py), put back in its place."""
    from sprigcast.core import backups

    for copy in backups.candidates(path):
        try:
            collection = SceneCollection.load(copy)
        except Exception as exc:
            logging.warning("backup %s can't be read either: %s", copy.name, exc)
            continue
        collection.save(path)
        RESTORED.append(copy)
        logging.warning("opened %s instead", copy)
        return collection
    return None


def load_collection(path: Path) -> SceneCollection:
    """Load the user's scene collection, or start from the bundled example on first run. If it can't be
    read, it's moved aside and its newest readable backup opens instead; with none, it starts fresh."""
    if path.exists():
        try:
            collection = SceneCollection.load(path)
        except Exception as exc:
            backup = path.with_suffix(".broken.json")
            path.replace(backup)
            SET_ASIDE.append(backup)
            logging.warning("could not read %s (%s); moved it to %s", path, exc, backup)
            collection = _from_backup(path)
            if collection is not None:
                collection.wrap_old_blooms()
                collection.sound_files_off_leaves()
                return collection
            logging.warning("no backup of %s could be read: starting fresh", path.name)
        else:
            if collection.wrap_old_blooms():  # blooms hold sprigs only: older blooms' sources move into one each
                backup = path.with_suffix(".before-sprigs.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
            moved = collection.sound_files_off_leaves()  # sound files live in Sound only (user 2026-12-19)
            if moved:
                backup = path.with_suffix(".before-sound-files.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
                logging.info("garden: %d sound file%s moved out of Leaves (they play with the same blooms)",
                             len(moved), "" if len(moved) == 1 else "s")
            retired = collection.retire_leaves()  # a plugin that became a tool (Critter Faces, 2026-12-27)
            if retired:
                backup = path.with_suffix(".before-tools.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
                logging.info("garden: now a tool in Tools › Plugins, so its leaves were removed: %s", ", ".join(retired))
            put = collection.place_by_hand()  # (user 2026-12-27 "Sprig only") no plugin is laid over every bloom
            if put:
                backup = path.with_suffix(".before-sprig-only.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
                logging.info("garden: Acorn Toss is a sprig you place now; it was put on the blooms it showed on: %s",
                             ", ".join(put))
            flat = collection.flatten_bloom_folders()  # blooms are one list now (user 2026-12-28)
            if flat:
                backup = path.with_suffix(".before-one-list.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
                logging.info("garden: %d bloom folder%s became one list of blooms", flat, "" if flat == 1 else "s")
            joined = collection.join_same_named()  # same-named sprigs that look the same are one (user 2026-12-29)
            if joined:
                backup = path.with_suffix(".before-one-sprig.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
                logging.info("garden: %d same-named sprig%s joined into one", joined, "" if joined == 1 else "s")
            twins = collection.tall_twins()
            if twins:
                backup = path.with_suffix(".before-vertical-twins.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
                logging.info("garden: on a vertical canvas, swapped for a vertical twin: %s", ", ".join(twins))
            try:
                grown = collection.fit_cards()
            except Exception:  # noqa: BLE001 (only cards' sizes: never stops SprigCast from opening)
                logging.warning("could not fit plugin cards to the vertical canvas", exc_info=True)
                grown = []
            if grown:
                backup = path.with_suffix(".before-vertical-cards.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
                logging.info("garden: plugin cards grown to their start size on a vertical canvas: %s",
                             ", ".join(grown))
            from sprigcast.plugin_store import adopt_built_in

            if adopt_built_in(collection):  # (user 2026-12-27) filters built in, and Gradient a part of Color
                backup = path.with_suffix(".before-built-in-plugins.json")
                if not backup.exists():
                    backup.write_bytes(path.read_bytes())
                collection.save(path)
            return collection
    text = resources.files("sprigcast.data").joinpath("default_scenes.json").read_text(encoding="utf-8")
    collection = SceneCollection.from_json(text)
    collection.wrap_blooms()
    collection.save(path)
    return collection


def app_icon():
    """The SprigCast S on transparency (data/logo.svg) as the window and taskbar icon."""
    from PySide6.QtGui import QIcon

    if sys.platform == "win32":
        try:  # without its own ID Windows groups SprigCast under python.exe and shows Python's icon
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Slothbloom.SprigCast")
        except Exception:
            pass
    with resources.as_file(resources.files("sprigcast.data").joinpath("logo.svg")) as path:
        return QIcon(str(path))


def brand_mark():
    """The bare S (data/mark.svg, mint with the pink live dot) for the header, where a tile would look boxed in."""
    from PySide6.QtGui import QIcon

    with resources.as_file(resources.files("sprigcast.data").joinpath("mark.svg")) as path:
        return QIcon(str(path))


def header_mark():
    """The header's S as the V1 mockup draws it (data/logo.svg): larger in its box, with a thin dark green
    outline so it holds on the pale Light header too."""
    from PySide6.QtGui import QIcon

    with resources.as_file(resources.files("sprigcast.data").joinpath("logo.svg")) as path:
        return QIcon(str(path))


LEAN_RECORDING = "migrations/recording_no_b_frames"


def lean_recording(collection: SceneCollection, remember: bool = True) -> bool:
    """Once: switch recordings from the old default of 2 B-frames to none (saves ~50 MB per canvas).

    Only the old default is changed; a value you picked yourself in Settings › Going Live › Destinations → Quality is kept, and
    so is anything you set after this ran. True if the collection changed.
    """
    from PySide6.QtCore import QSettings

    settings = QSettings()
    if remember and settings.value(LEAN_RECORDING, False, type=bool):
        return False
    changed = collection.recording.encoder.b_frames == 2
    if changed:
        collection.recording.encoder.b_frames = 0
    if remember:
        settings.setValue(LEAN_RECORDING, True)
    return changed


LEAN_STREAM = "migrations/stream_no_b_frames"


def lean_stream(collection: SceneCollection, remember: bool = True) -> bool:
    """Once: switch streams from the old default of 2 B-frames to none.

    Without B-frames a stream runs on SprigCast's own NVENC encoder instead of FFmpeg's, about 150 MB
    less while live (soak test, 2026-11-13). A value picked by hand in Settings › Going Live › Destinations → Quality is kept.
    """
    from PySide6.QtCore import QSettings

    settings = QSettings()
    if remember and settings.value(LEAN_STREAM, False, type=bool):
        return False
    changed = collection.stream_encoder.b_frames == 2
    if changed:
        collection.stream_encoder.b_frames = 0
    if remember:
        settings.setValue(LEAN_STREAM, True)
    return changed


def _quiet_start_log() -> None:
    """Started without a console (pythonw, e.g. from "Start with Windows"): keep messages in a file."""
    if sys.stderr is not None:
        return
    try:
        folder = config_dir()
        folder.mkdir(parents=True, exist_ok=True)
        log = open(folder / "sprigcast.log", "w", encoding="utf-8", buffering=1)  # noqa: SIM115
        from sprigcast.core.privacy import ScrubbingStream

        sys.stdout = sys.stderr = ScrubbingStream(log)  # nothing personal in it either (core/privacy.py)
    except OSError:
        pass


APP_MUTEX = "SprigCastAppMutex"  # the installer's AppMutex: Setup and Uninstall wait while this exists
_mutex = None


def _announce_running() -> None:
    """Windows: hold a named mutex while SprigCast runs, so Setup and Uninstall can ask you to close it."""
    global _mutex
    if sys.platform != "win32":
        return
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _mutex = kernel32.CreateMutexW(None, False, APP_MUTEX)  # released by Windows when the process ends


def _trust_windows_certificates() -> None:
    """Windows: Python's web requests check certificates the way Windows does, so an older PC fetches a root
    certificate it doesn't have yet instead of failing. The update check, Twitch sign-in and stream titles all
    failed with "certificate verify failed" on a tester's donated Windows 10 PC (2026-11-22)."""
    if sys.platform != "win32":
        return
    try:
        import truststore

        truststore.inject_into_ssl()
    except Exception as exc:  # noqa: BLE001 - Python's own check stays, as before
        logging.getLogger(__name__).info("certificates: Python's own list (%s)", exc)


def inside_package() -> str:
    """The Windows app package this process runs inside, or "" (the normal case).

    A program started by a Microsoft Store app (Store Python, for one) can inherit that app's package: Windows then
    keeps its registry and AppData writes in the package's private copy, so this SprigCast reads your settings but
    whatever it saves (paired devices, settings) is gone for SprigCast started any other way."""
    if sys.platform != "win32":
        return ""
    import ctypes

    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        length = ctypes.c_uint32(0)
        result = kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        if result == 15700:  # APPMODEL_ERROR_NO_PACKAGE
            return ""
        buffer = ctypes.create_unicode_buffer(max(1, length.value))
        if kernel32.GetCurrentPackageFullName(ctypes.byref(length), buffer) == 0:
            return buffer.value or "a package"
    except (AttributeError, OSError):
        return ""
    return ""


# The parts of PyAV the media, camera, recording, replay and stream threads use. Imported here, on the main
# thread, before any of them starts: when two threads import PyAV at the same moment, Python hands one of them the
# half-made module ("partially initialized module 'av.video.reformatter'", "no attribute 'formats_available'",
# "Cannot convert AudioFrame to Frame") and everything that records or plays breaks until a restart.
AV_MODULES = ("av", "av.logging", "av.audio.frame", "av.video.frame", "av.video.reformatter", "av.codec.hwaccel")


def say_libav_lines_when_they_happen() -> None:
    """PyAV holds back a line FFmpeg says twice in a row and writes "(repeated N more times)" only when a
    different line comes, even when the line was below the level being logged. So a camera's refused modes from
    going live ("Could not set video options", which SprigCast reports itself) showed up as errors minutes later,
    in the millisecond a place stopped and FFmpeg said something else (live 2026-11-21). With this off, each
    line is written when it is said, or not at all."""
    import av.logging

    av.logging.set_skip_repeated(False)


def import_av() -> bool:
    import importlib

    try:
        for name in AV_MODULES:
            importlib.import_module(name)
        say_libav_lines_when_they_happen()
    except Exception as exc:  # noqa: BLE001 - a broken PyAV: each user of it says so in its own words
        logging.error("PyAV could not be loaded (%s): videos, cameras, recording and streaming won't work", exc)
        return False
    return True


ALREADY_OPEN_MS = 5000  # the "already open" notice closes by itself after this


def say_already_open(app) -> None:
    """A second launch: say SprigCast is already open (its window comes to the front), then this copy ends."""
    from PySide6.QtCore import QTimer

    from sprigcast.app.starting import StartingCard

    card = StartingCard(brand_mark(), "SprigCast is already open", "It only runs once. Its window is in front.",
                        dots=False, ok=True)
    card.destroyed.connect(app.quit)
    QTimer.singleShot(ALREADY_OPEN_MS, card.done)
    card.show()
    card.activateWindow()
    app.exec()


def second_launch(app) -> bool:
    """Another copy holds the single-copy mutex. While it's still starting, say so (and wait); once it answers,
    say it's already open. True: this copy ends. False: the other copy closed (a restart), so this one opens."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import single_instance
    from sprigcast.app.starting import StartingCard

    notice = None

    def waiting() -> None:
        nonlocal notice
        if notice is None:
            if single_instance.last_silent:  # closed a moment ago and still finishing (tester row 109)
                notice = StartingCard(brand_mark(), "SprigCast is still closing", "It opens again by itself. Please wait")
            else:
                notice = StartingCard(brand_mark(), "SprigCast is still starting", "It opens by itself. Please wait")
            notice.show()
        QApplication.processEvents()  # only this notice is on screen yet: keeps its dots moving

    answered = single_instance.wait_for_first_copy(waiting=waiting)
    if notice is not None:
        notice.done()
    if answered:
        # Said in the log: two copies started 8 s apart after an update and the second one's four lines ended
        # with no reason (CRGPlays, 2026-11-27).
        logging.info("another copy of SprigCast is open (or was starting): this one closes, that window comes "
                     "forward")
        say_already_open(app)
    else:
        logging.info("the other copy of SprigCast closed while this one waited: this one opens")
    return answered


def run() -> None:
    import time

    from sprigcast.core import pacing as _gc_rule

    _gc_rule.collect_only_on_main_thread()  # before any thread starts: a worker's collection crashed start-up
    _gc_rule.start_memory_trace()  # SPRIGCAST_TRACE_MEMORY=1 only (a test PC): where Python's memory goes
    began = time.perf_counter()
    off = os.environ.get("SPRIGCAST_ENGINE", "").strip().lower() == "python"
    if off:  # the tests' way to have nothing drawn; it chose the older engine before 0.7 test build 13
        del os.environ["SPRIGCAST_ENGINE"]
    QCoreApplication.setApplicationName("SprigCast")
    QCoreApplication.setOrganizationName("Slothbloom")
    from sprigcast.core import systems

    systems.private_settings()  # Linux and macOS: the settings folder is this user's alone
    spared = systems.spare_a_core()  # Linux drawing on the CPU: one core stays free for the window (before any drawing)
    from sprigcast.core import pacing as _pacing

    apart = _pacing.big_blocks_apart()  # Linux: before anything big is made, freed big blocks go back at once
    shrunk = systems.shrink_to_fit()  # a small screen at a large text size: drawn smaller so the window fits
    systems.mend_general_settings()  # Linux: settings saved under "general" read back under their own name
    from sprigcast.app import single_instance

    first_copy = single_instance.claim()  # at once: a slow start mustn't let a second click open a second copy
    _announce_running()
    _trust_windows_certificates()
    _quiet_start_log()
    from sprigcast.core import thread_names

    thread_names.install()  # crash dumps name the thread (Windows)
    if sys.stderr is not None:
        from sprigcast.app.logbook import crash_dumps_all_threads

        # if a native library crashes, print where instead of closing silently (only its own thread on Windows)
        faulthandler.enable(all_threads=crash_dumps_all_threads())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from sprigcast.core.quiet import quiet_libraries

    quiet_libraries()
    from sprigcast.app import logbook

    logbook.setup()  # Documents\SprigCast\Logs: today's log, one report per stream, crashes
    if off:
        logging.info("SPRIGCAST_ENGINE=python is set on this computer and means nothing now: Sapwood draws")
    systems.stay_on_time_on_mac()  # no App Nap or late timers for the render ticks (said in the log)
    if first_copy:
        from sprigcast.render import early_card

        early_card.start()  # macOS: the graphics card wakes while the settings and the garden are read
    logbook.catch_unhandled()  # errors nobody caught reach the log, not a console that isn't there
    from sprigcast.app import crash_dump

    crash_dump.install(logbook.log_dir())  # a native crash leaves a small dump beside crash.log (Windows)
    if shrunk:
        logging.info("small screen: SprigCast draws itself at %s of the screen's text size so its window fits "
                     "(QT_SCALE_FACTOR); text is drawn with FreeType there, which spaces letters right at a "
                     "part scale", shrunk)
    if spared:  # said so a test can tell it was set (a change made in here doesn't show in /proc)
        logging.info("drawing on the CPU would use %s threads, leaving one core for the window (LP_NUM_THREADS=%s; "
                     "a graphics driver ignores it)", spared, spared)
    if apart:
        logging.info("memory: big blocks (from %d KB) go straight back to Linux when freed", _pacing.BIG_BLOCK // 1024)
    from sprigcast import sprigcore
    from sprigcast.core import graphics_card

    graphics_card.remember_start()  # Settings says a new choice waits for a restart
    if systems.is_linux():  # the card chosen in Settings, before anything draws (Settings → Video → This PC)
        graphics_card.apply_linux()
    if sprigcore.engine_choice() == "native":  # always, but in tests
        cards = sprigcore.adapters()
        logging.info("native engine: %s, cards %s",
                     "loaded" if sprigcore.available() else "not available",
                     [c["name"] + (f" ({c['screens']} screen{'s' if c['screens'] != 1 else ''})"
                                   if c.get("screens") else "") for c in cards])
        picked = graphics_card.chosen()
        if picked:
            logging.info("graphics card: %s chosen in Settings", picked)
        split = sprigcore.hybrid_split(cards, picked)
        if split is not None:  # (app/main_window.py _hybrid_previews)
            sprigcore.HYBRID = split
            logging.info("hybrid laptop: SprigCast draws on %s, the screen is on %s: previews at 15 a second, "
                         "at most 1280x720", *split)
    if systems.is_linux() or systems.is_mac():
        logging.info(systems.start_line())
    import_av()
    package = inside_package()
    if package:
        logging.warning("started inside the Windows app package %s (by a Microsoft Store app): settings and "
                        "pairings saved now are kept in that package's own copy, not SprigCast's", package)
    # One OpenGL context family for every view that draws with OpenGL (set before the app exists).
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    from sprigcast.app.theme import use_light_font_engine

    use_light_font_engine()  # 16 MB less than Qt's default on Windows
    # The renderer and the window share Python's lock. By default a thread busy in Python keeps it up to
    # 5 ms before handing it over, and the renderer asks for it several times a frame: while the window
    # rebuilt itself after a bloom switch, that added up to a dropped frame. 1 ms keeps it on time.
    sys.setswitchinterval(0.001)
    from sprigcast.app import linux_desktop

    linux_desktop.prefer_xwayland()  # Wayland desktops: through XWayland, so the share question opens in front
    if linux_desktop.name_app():  # before the first window: a Linux desktop called the app "python3" otherwise
        # And its entry in the apps list before that too (one small file, compared and left alone when right):
        # written later, the first start's "is ready" notice still said "sprigcast" with no icon (test build 18).
        with resources.as_file(resources.files("sprigcast.data").joinpath("logo.svg")) as logo:
            linux_desktop.keep_entry(str(logo))
    # (Maple, 0.6 test build 3) macOS names the app menu ("About …", "Quit …") from the program's first word when
    # the bundle's name doesn't reach Qt: it read "main.py". The menus are in the Mac's own bar since #1396.
    qt_args = ["SprigCast", *sys.argv[1:]] if systems.is_mac() else sys.argv
    app = QApplication(qt_args)
    refit = systems.shrink_after_start(app.primaryScreen())  # Linux and macOS: the screen is only known now
    if refit:  # Qt reads the scale when an app is made: this one goes, before it has made anything
        app.shutdown()
        del app
        app = QApplication(qt_args)
        # The app that went took SprigCast's desktop name with it: GNOME's "is ready" notice then said "python3"
        # with a plain icon on a scaled screen (Ubuntu test PC, build 23, row 100).
        linux_desktop.name_app()
        logging.info("small screen: SprigCast draws itself at %s of the screen's text size so its window fits "
                     "(QT_SCALE_FACTOR)", refit)
    from sprigcast.core.workers import warm_qt_enums

    warm_qt_enums()  # before any worker paints: two threads setting up Qt's enums at once crash the app
    app.setApplicationName("SprigCast")
    app.setOrganizationName("Slothbloom")
    app.setApplicationVersion(__version__)
    if systems.is_linux():
        linux_desktop.say_desktop(app.platformName())
        from sprigcast.core import graphics_card

        graphics_card.warm()  # lspci off the window's thread (Settings asks later)
    from sprigcast.core import lang

    lang.use_for_qt(app)
    from sprigcast.app import settings_keeper

    settings_keeper.restore(config_dir())  # any setting gone missing comes back from the copy (see there)
    systems.keep_general_mended()  # Linux: and again whenever another program writes the settings file
    from PySide6.QtCore import QSettings as _Settings

    if not _Settings().value("setup/getting_started_done", False, type=bool):  # getting_started.DONE: a new profile
        from sprigcast.output import keys

        keys.start_saved_list()  # Linux, macOS: the password store isn't asked about keys nobody has saved (row 88)
    app.aboutToQuit.connect(lambda: settings_keeper.keep(config_dir()))
    from PySide6.QtCore import QTimer

    # A copy even if closing is cut short; made aside, so the window and the show don't wait for the file
    QTimer.singleShot(30_000, lambda: settings_keeper.keep_aside_soon(config_dir()))
    app.setWindowIcon(app_icon())
    app_at = time.perf_counter() - began
    from sprigcast.app import autostart

    starting = None
    if first_copy and not autostart.start_minimized(sys.argv):
        from sprigcast.app.starting import show_starting

        starting = show_starting(brand_mark())  # on screen now: a slow PC's start can take most of a minute

    def stop_starting() -> None:
        nonlocal starting
        if starting is not None:
            starting.done()
            starting = None

    from sprigcast.core.painted import brand_fonts

    brand_fonts()  # Nunito for the text plugins (timer, clock, Now playing)
    from sprigcast.app import crash_report

    if first_copy:
        if single_instance.ask_running_copy():  # already open (no mutex: not Windows): that window comes forward
            logging.info("another copy of SprigCast is open: this one closes, that window comes forward")
            say_already_open(app)
            sys.exit(0)
    elif second_launch(app):  # open or still starting: that window comes forward instead
        sys.exit(0)
    elif not autostart.start_minimized(sys.argv):  # the other copy closed (a restart): this one is the start now
        from sprigcast.app.starting import show_starting

        starting = show_starting(brand_mark())
    from sprigcast.app import warm_files

    # The parts loaded later, read ahead off the window's thread (virus scans, cold disks: app/warm_files.py). Started
    # before the garden and the window, not after: on a 4 GB PC most of the 45 s they took was the window's thread
    # waiting on the disk for files it imports (Mike, build 20: find_spec/_path_stat under MainWindow.__init__).
    warm_files.start()
    shown: list = []  # the window, once it exists (a second launch before then just waits)
    server = single_instance.listen(lambda: shown and single_instance.bring_forward(shown[0]), app)
    from sprigcast.app import control_server

    control_server.open_early(app)  # Streamer.bot and friends sign in while SprigCast starts (answered once it's up)
    crashed = crash_report.check(config_dir(), logbook.crash_log())  # did the last run close cleanly?
    from sprigcast.output.recorder import tidy_unfinished

    tidy_unfinished()  # a recording cut before its first frame holds only its header and can't be opened (row 119)
    app.aboutToQuit.connect(lambda: crash_report.closed_cleanly(config_dir()))
    # Windows' Restart Manager (the installer) and signing out ask through the session: the close log line says so
    def session_end(_manager) -> None:
        app.setProperty("sprigcast_session_end", True)
        crash_report.session_ending(config_dir())  # ended by Windows before closing: not a crash next start

    app.commitDataRequest.connect(session_end)
    from PySide6.QtCore import QObject, Signal

    from sprigcast.core import windows_session

    class _Ending(QObject):  # Windows ending the session, learnt on a helper's thread: closed on the window thread
        now = Signal()

    ending = _Ending(app)

    def close_with_windows() -> None:
        session_end(None)
        app.setProperty("sprigcast_windows_ending", True)
        app.closeAllWindows()
        app.quit()

    ending.now.connect(close_with_windows)  # queued from other threads
    windows_session.on_ending(lambda: crash_report.session_ending(config_dir()))  # at once, from any thread
    windows_session.on_ending(ending.now.emit)
    from sprigcast.app import safe_mode

    def ask_safe(*args, **kwargs):
        stop_starting()  # never over the question
        return safe_mode.ask(*args, **kwargs)

    safe = safe_mode.choose(sys.argv, crashed, autostart.start_minimized(sys.argv), ask_safe)

    from sprigcast.app import priority
    from sprigcast.app.theme import apply_theme

    priority.apply()  # stay smooth next to games: CPU priority from Settings, GPU work scheduled first
    from sprigcast.plugins import ensure_example, load_plugins

    from sprigcast.core import pacing as _pacing

    # (Mike, build 20) 24 s went between the app and its garden on a 4 GB PC with nothing to say where
    loading = _pacing.watch_slow_step("loading plugins and the garden")
    apply_theme(app)
    from sprigcast.app import wheel_guard

    wheel_guard.install(app)  # the wheel scrolls the page, not a drop-down you didn't click
    plugins_dir = config_dir() / "plugins"
    if safe:
        from sprigcast.plugins import PluginReport

        plugins = PluginReport()  # none this time (app/safe_mode.py)
    else:
        try:
            ensure_example(plugins_dir)
        except OSError as exc:
            logging.warning("could not create %s: %s", plugins_dir, exc)
        try:
            from sprigcast.plugin_store import refresh_installed

            refresh_installed(plugins_dir)  # store plugins you added get this version's fixes
        except OSError as exc:
            logging.warning("could not update store plugins: %s", exc)
    try:
        from sprigcast.app.leftovers import clean_up

        clean_up(config_dir())  # what features taken out of SprigCast left on this PC, once
    except Exception as exc:  # noqa: BLE001 (never stops SprigCast from opening)
        logging.warning("could not tidy up after removed features: %s", exc)
    if not safe:
        plugins = load_plugins(plugins_dir)

    from sprigcast.app.main_window import MainWindow

    from sprigcast.core.gardens import Shelf

    shelf = Shelf(config_dir())  # Gardens and Paths; the first run with them keeps your setup as "Main"
    scenes_path = shelf.garden_file()
    had_garden = scenes_path.exists()
    try:
        collection = load_collection(scenes_path)
    except Exception as exc:
        from sprigcast.app import message as msgbox

        stop_starting()
        loading()
        msgbox.critical(None, tr("SprigCast"), tr("Could not load scenes:\n{exc}", exc=exc))
        sys.exit(1)

    from sprigcast.app.settings_window import apply_pending_video

    changed = apply_pending_video(collection)  # canvas size / fps changed in Settings → Video last time
    changed = lean_recording(collection) or changed
    changed = lean_stream(collection) or changed
    try:
        from sprigcast.plugin_store import plugin_kinds

        filed = collection.file_plugin_sprigs(plugin_kinds())  # older plugin sprigs go in the Plugins folder
        if filed:
            logging.info("garden: %d plugin sprig%s filed in the Plugins folder", filed, "" if filed == 1 else "s")
        changed = bool(filed) or changed
    except Exception:  # noqa: BLE001 (only the list's tidiness: never stops SprigCast from opening)
        logging.warning("could not file plugin sprigs", exc_info=True)
    if changed:
        collection.save(scenes_path)
    broken = scenes_path.with_suffix(".broken.json") in SET_ASIDE  # unreadable: a backup or a fresh start
    restored = RESTORED[-1] if broken and RESTORED else None
    fresh = not had_garden or (broken and restored is None)
    if fresh and shelf.path_file().exists():
        try:  # a new or rebuilt garden: your path's settings go into it, not the other way round
            shelf.load_path(shelf.path()).apply_to(collection)
            collection.save(scenes_path)
        except (OSError, ValueError) as exc:
            logging.warning("could not read the path: %s", exc)
    try:
        shelf.sync_path(collection)  # the garden holds the newest copy of the path in use
    except OSError as exc:
        logging.warning("could not save the path: %s", exc)
    garden_at = time.perf_counter() - began
    loading()
    from sprigcast.core import opening

    opening.begin()  # what nobody needs in the first seconds waits (core/opening.py)
    made = _pacing.watch_slow_step("making the window")  # says where it is if this takes over 5 s
    try:
        window = MainWindow(collection, scenes_path, plugins_dir, shelf=shelf)
    finally:
        made()
    window_at = time.perf_counter() - began
    window._disk_free_gb(window._recordings_folder())  # measured now on a worker, ready for Garden check
    window.start_in_live()  # always opens on Live, not the screen it closed on
    try:
        from sprigcast.app.leftovers import clean_up_recordings

        clean_up_recordings(window._recordings_folder())  # Auto clip's unkept suggestions, once
    except Exception as exc:  # noqa: BLE001 (never stops SprigCast from opening)
        logging.warning("could not tidy up Auto clip's suggestions: %s", exc)
    shown.append(window)
    window._single_copy = server  # kept alive with the window
    if broken:  # its file couldn't be read: say so once, what opened instead, and where the old one is kept
        from PySide6.QtCore import QTimer

        from sprigcast.core import backups

        opened = f"so SprigCast opened {backups.when(restored)}" if restored else "so it started fresh"
        from sprigcast.app import message as msgbox

        QTimer.singleShot(1500, lambda: msgbox.warning(
            window, tr("SprigCast"), tr("{name} couldn't be read, {opened}.\nThe old file is kept as:\n{value}", name=shelf.garden().name, opened=opened, value=scenes_path.with_suffix('.broken.json'))))
    window.plugin_report = plugins
    if safe:
        window.setWindowTitle(tr("{value} (safe mode)", value=window.windowTitle()))
    autostart.refresh()
    from sprigcast.core import watchdog

    watchdog.start()  # a helper past a safe memory limit restarts on its own (upgrade list S2)
    # Said each start: the tester's PC took close to a minute and nothing told where (2026-11-22)
    logging.info("start-up: window up after %.1f s (app made at %.1f s, garden loaded at %.1f s, window made at "
                 "%.1f s)%s", time.perf_counter() - began, app_at, garden_at, window_at, since_launch())
    if autostart.start_minimized(sys.argv):
        window.show_minimized_drawn()  # drawn once first: opening it later shows it at once
    else:
        window.show()
        stop_starting()  # the window takes its place
        from PySide6.QtCore import QTimer

        QTimer.singleShot(1500, window.first_run_optimizer)  # once: Optimize for this PC
        if crashed is not None:
            from sprigcast.app import problem_report, share_reports

            if safe_mode.unattended():  # nobody answered the safe mode question: no card waiting over the window
                logging.info("report: crash card not shown: nobody answered the safe mode question (it's in the "
                             "log; Help › Send Feedback sends it)")
                window.statusBar().showMessage(tr("SprigCast closed unexpectedly last time. Help › Send Feedback "
                                               "sends a report."), 60_000)
            elif share_reports.covers("crash"):  # Share logs automatically: send it, no card (user 2026-11-27)
                logging.info("report: crash report sent automatically (Share logs automatically is on)")
                problem_report.send_report(window, "", True, crashed, show_result=False)
                window.statusBar().showMessage(tr("SprigCast closed unexpectedly last time. Its log was sent to help "
                                               "fix it."), 30_000)
            else:
                QTimer.singleShot(1200, lambda: problem_report.ask(window, crashed))  # what happened? send it?
    from PySide6.QtCore import QTimer

    from sprigcast.core import pacing, painted

    pacing.collect_on_main_thread()  # Qt objects in cycles are never freed on another thread (crashed tests)
    pacing.watch_gc()  # logs slow garbage collections (they made the late frames in long streams)
    beat_ms, watch_s = pacing.watch_window()  # SPRIGCAST_UI_STALL_MS=50: every window stall from 50 ms, with where
    pacing.note_freezes(logbook._crash_file)  # Mac, Linux: and when everything stops for good, where each thread was
    pacing.watch_stalls(interval=watch_s)  # names the thread whenever something holds everything up for 200 ms
    from sprigcast.app.file_pick import quiet_file_pickers

    quiet_file_pickers()  # (Mike, build 20) browsing for a file in the system's picker isn't the window stuck
    beat = QTimer(window)  # and whenever the window itself stops answering, where it was (pacing.ui_beat)
    if beat_ms < pacing.UI_BEAT_MS:
        beat.setTimerType(Qt.PreciseTimer)
    beat.timeout.connect(pacing.ui_beat)
    beat.start(beat_ms)
    QTimer.singleShot(opening.AFTER_SHOWN_MS, opening.over)
    QTimer.singleShot(8000, pacing.tame_gc)  # once start-up is done: freeze what it made
    collect = QTimer(window)  # then a small collection every few seconds instead of a long one every ten minutes
    collect.timeout.connect(lambda: pacing.housekeeping("tidy", pacing.tidy))
    collect.timeout.connect(lambda: pacing.housekeeping("unused pictures", painted.forget_unused))
    collect.start(pacing.TIDY_EVERY_MS)
    tidy = QTimer(window)  # and the minute's housekeeping
    # Each piece waits for the end of a frame and they run seconds apart (see pacing.housekeeping): together, at
    # once, they made a late frame on the same second of the minute on the PC (2026-11-17).
    tidy.timeout.connect(lambda: QTimer.singleShot(  # which threads come and go, for the next long test
        20_000, lambda: workers.run(pacing.watch_threads, name="thread count")))
    from sprigcast.sources import fonts

    QTimer.singleShot(15_000, fonts.warm)  # the font list ahead of the Text pop-up (Mac/Linux open every font file)
    tidy.timeout.connect(lambda: QTimer.singleShot(  # and the whole process's page faults a second
        25_000, lambda: workers.run(pacing.watch_faults, name="page faults")))
    # (on a shared worker: asking Windows for the process's thread count held the window about 50 ms, 2026-11-19)
    tidy.timeout.connect(lambda: QTimer.singleShot(  # and where memory goes, every 10 minutes
        40_000, lambda: pacing.housekeeping("memory line", pacing.watch_memory)))
    tidy.timeout.connect(lambda: QTimer.singleShot(  # and which threads use the CPU, every 5 minutes
        50_000, lambda: threading.Thread(target=pacing.watch_cpu, name="CPU by thread", daemon=True).start()))
    # (on its own thread: naming ~100 native threads held the window 340 ms on the PC, 2026-11-17)
    tidy.start(pacing.MINUTE_MS)
    from sprigcast.core import warm, workers

    def _warm_art():  # the sloth pictures pop-ups show (app/empty.py)
        from sprigcast.app.empty import warm_art

        warm_art()

    def warm_up():  # see core/warm.py
        encoders = (window.collection.recording.encoder.model_copy(), window.collection.stream_encoder.model_copy())
        workers.run(lambda: (warm.warm(), warm.warm_encoders(*encoders), warm.warm_this_pc(), _warm_art(), warm.keep_aside()),
                    name="warm-up")

    from sprigcast.sources import android_screen

    # Where Google's adb goes if Android Screen downloads it for you (sources/android_screen.py)
    android_screen.ADB_HOME = Path(QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppDataLocation)) / "adb"
    warm_after = warm.warm_after_ms()  # later on a PC with little memory (core/warm.py)
    QTimer.singleShot(warm_after, warm_up)
    from sprigcast.app.theme import warm_card_shadow

    QTimer.singleShot(warm_after + 1_000, lambda: warm_card_shadow(window))  # the shadow pop-ups share
    if warm_after != warm.WARM_AFTER_MS:
        logging.getLogger(__name__).info("warm-up: in %d s, slowly (this %s has little memory)", warm_after // 1000,
                                         systems.MACHINE)
    workers.run(warm.warm_keyring, name="warm-keyring")  # now: a stream key or chat sign-in may want it soon
    QTimer.singleShot(20_000, pacing.trim_working_set_later)  # start-up's one-time pages (imports, shaders) go back
    from sprigcast.app import engine_warning

    engine_warning.install(window)  # says when the picture stopped
    if plugins.failed:
        names = ", ".join(plugins.failed)
        window.statusBar().showMessage(tr("Some plugins failed to load: {names} (details in the console)", names=names), 20000)
    pacing.use_exit_guard()  # closing can't hang for ever (pacing.exit_guard)
    from sprigcast.app import unix_signals

    # Linux and macOS: signing out or shutting down is a clean close, even if the system ends it part way
    unix_signals.install(app, window, lambda: crash_report.closed_cleanly(config_dir()))
    from sprigcast.core import crash_test

    crash_test.schedule(QTimer.singleShot)  # SPRIGCAST_CRASH_TEST: crash on purpose, for testing the crash guard
    code = app.exec()
    window.engine.finish_stopping()  # the window is gone: now wait for drawing and sound to stop
    from sprigcast import community

    community.finish_saves()  # before a new copy reads them
    if app.property("sprigcast_restart"):  # Settings' Restart now
        if server is not None:
            server.close()  # let go first, or the new copy would only bring this closing one forward
        if not app.property("sprigcast_restart_waiting"):  # Windows (Linux and a Mac started theirs at the click)
            relaunch()
    sys.exit(code)


def since_launch() -> str:
    """"; N s since the program was started" for the start-up line: the time before SprigCast's own first line
    of code (Windows loading Python and its libraries from a slow disk) was 2 min 10 s on a virtual PC shaped
    like a tester's, and the line said 86 s (test build 16, 2026-11-28). "" when the system can't say."""
    try:
        import time

        import psutil

        return f"; {time.time() - psutil.Process().create_time():.1f} s since the program was started"
    except Exception:  # noqa: BLE001
        return ""


if __name__ == "__main__":
    run()
