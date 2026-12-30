"""The logbook: everything worth checking later, in one folder (Documents\\SprigCast\\Logs).

* ``sprigcast YYYY-MM-DD.log``: every message SprigCast logs that day (encoder choices, stream
  summaries, the Optimize wizard's findings, warnings and errors).
* ``stream YYYY-MM-DD HH-MM-SS.txt``: one per stream. What went live and how (destinations, sizes,
  bitrates, encoder path, shared encoders, the PC), then every 5 seconds a line per destination
  (bitrate actually sent, frames, drops, upload backlog, auto-pilot), then the end-of-stream summary.
* ``crash.log``: where a native library crashed, if one ever does (a section per run, by process id),
  and on the next start what Windows recorded about it (app/crash_report.py).

Day logs and stream reports older than 14 days are deleted at start-up (Settings › App › Your Data:
7, 14, 30 or 90 days, or Forever). SPRIGCAST_LOG_DIR puts the folder somewhere else.

Nothing personal reaches these files: every handler, every stream report line and crash.log go through
core/privacy.py (keys, tokens, passwords, addresses past their host, the user and PC name, e-mails, public IPs,
device serials, channel names). What faulthandler writes straight to a file is scrubbed at the next start.
"""

from __future__ import annotations

import atexit
import contextlib
import logging
import os
import queue
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from sprigcast.core import privacy

log = logging.getLogger(__name__)

KEEP_DAYS = 14
KEEP_SETTING = "logs/keep_days"  # QSettings: 0 = keep forever
KEEP_CHOICES = (7, 14, 30, 90, 0)


def keep_days() -> int:
    """How many days of logs and stream reports to keep (Settings → Recording → File names); 0 keeps them all."""
    try:
        from PySide6.QtCore import QSettings

        days = int(QSettings().value(KEEP_SETTING, KEEP_DAYS) or 0)
    except Exception:
        return KEEP_DAYS
    return max(0, days)
EVERY_S = 5.0
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_handler: logging.Handler | None = None
_crash_file = None


def crash_log() -> Path | None:
    return Path(_crash_file.name) if _crash_file is not None else None


def log_dir() -> Path:
    custom = os.environ.get("SPRIGCAST_LOG_DIR", "").strip()
    if custom:
        return Path(custom)
    from sprigcast.core import systems

    own = systems.log_dir()  # Linux and macOS have their own places for logs
    if own is not None:
        return own
    try:
        from PySide6.QtCore import QStandardPaths

        docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    except Exception:
        docs = ""
    return Path(docs or Path.home() / "Documents") / "SprigCast" / "Logs"


def _prune(folder: Path, now: datetime, days: int | None = None) -> int:
    """Delete day logs (sprigcast *.log) and stream reports (stream *.txt) older than `days`. Returns how many."""
    days = keep_days() if days is None else days
    if days <= 0:
        return 0
    cutoff = (now - timedelta(days=days)).timestamp()
    removed = 0
    for path in [*folder.glob("sprigcast *.log"), *folder.glob("stream *.txt")]:
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            pass
    return removed


def setup(now: datetime | None = None) -> Path | None:
    """Send every log message to today's file too (call once at start). Returns the file, or None."""
    global _handler, _crash_file
    now = now or datetime.now()
    folder = log_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
        removed = _prune(folder, now)
        remember_personal()
        path = folder / f"sprigcast {now:%Y-%m-%d}.log"
        _sweep(folder, path)
        if not path.exists() or path.stat().st_size == 0:
            # A UTF-8 mark first, so Notepad and PowerShell 5.1 read "EƖgato" and "×" as written, not as "EÆ–gato"
            # and "Ã—" (row 213, build 35). Python reading the file with utf-8 skips nothing it needs.
            path.write_bytes(b"\xef\xbb\xbf")
        handler = logging.FileHandler(path, encoding="utf-8")
    except OSError as exc:
        log.warning("no log file (%s)", exc)
        return None
    handler.setFormatter(privacy.ScrubbingFormatter(_Formatter(FORMAT)))
    handler.setLevel(logging.INFO)
    handler = OffThread(handler)  # the file is written on its own thread: a slow disk never holds a caller
    handler.setLevel(logging.INFO)
    handler.addFilter(Floods())
    quiet_live_flv()
    root = logging.getLogger()
    if _handler is not None:
        root.removeHandler(_handler)
        _handler.close()
    root.addHandler(handler)
    if _warnings not in root.handlers:
        root.addHandler(_warnings)
    privacy.guard_root()  # the console too
    if root.level > logging.INFO or root.level == logging.NOTSET:
        root.setLevel(logging.INFO)
    _handler = handler
    try:
        import faulthandler

        if _crash_file is None:
            _crash_file = open(folder / "crash.log", "a", encoding="utf-8")  # noqa: SIM115 (open for the run)
            from sprigcast.app.crash_report import section_header

            _crash_file.write(section_header(now=now, version=_version()))  # whose crash it is, if one comes
            _crash_file.flush()
            faulthandler.enable(file=_crash_file, all_threads=crash_dumps_all_threads())
    except (OSError, RuntimeError):
        pass
    logging.getLogger("sprigcast").info("SprigCast %s started; logs in %s%s", _version(), folder,
                                        f" ({removed} older than {keep_days()} days removed)" if removed else "")
    return path


class _Warnings(logging.Handler):
    """Counts warnings and errors as they're logged, for Send Feedback's "Log · 2 Warnings" (no file read)."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.count = 0

    def emit(self, record: logging.LogRecord) -> None:
        self.count += 1


_warnings = _Warnings()


def warnings_seen() -> int:
    """Warnings and errors logged since SprigCast started."""
    return _warnings.count


def flush() -> None:
    """Everything logged so far is in the file (a report about to read it)."""
    if _handler is not None:
        _handler.flush()


# COM's own handled "can't call out during an input call" (0x8001010d), noted by faulthandler as the window's Close
# button was pressed, just before the window started closing and turned the notes off (Dew, 0.7 build 11: closing
# normally put "Windows fatal exception" in crash.log again). A note like that, with the closing line right after it,
# is no crash: it is taken out at the next start, before anything reads crash.log.
_CLOSING_NOTE = re.compile(r"Windows fatal exception: code 0x8001010d\n(?:(?!Windows fatal exception)(?!=== )[^\n]*\n)"
                           r"{0,200}?(?=closing: crash notes off)")


def drop_closing_notes(text: str) -> tuple[str, int]:
    """crash.log's text without the handled 0x8001010d notes written while closing, and how many went."""
    return _CLOSING_NOTE.subn("", text)


def _tidy_crash_log(path: Path) -> None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        tidy, gone = drop_closing_notes(text)
        if gone:
            path.write_text(tidy, encoding="utf-8")
    except OSError:
        pass


def _sweep(folder: Path, today: Path) -> None:
    """What faulthandler wrote straight to crash.log or today's log last run is scrubbed now, before this run
    writes to them; older logs (anything an older SprigCast wrote) on a side thread that rests as it goes."""
    if (folder / "crash.log").exists():
        _tidy_crash_log(folder / "crash.log")
    first = [p for p in (folder / "crash.log", today) if p.exists()]
    privacy.sweep(folder, first)
    rest = [p for p in privacy.log_files(folder) if p not in first]
    if rest:
        import threading

        threading.Thread(target=privacy.sweep, args=(folder, rest), kwargs={"pause": 0.01}, name="log-sweep",
                         daemon=True).start()


def remember_personal() -> None:
    """The chat channels named in Settings: hidden from the log even before a chat reader starts."""
    try:
        import json

        from PySide6.QtCore import QSettings

        settings = QSettings()
        names = json.loads(str(settings.value("chat/names", "") or "{}"))
        old = str(settings.value("chat/twitch_channel", "") or "")
    except Exception:
        return
    if isinstance(names, dict):
        privacy.remember_name(old, *[n for n in names.values() if isinstance(n, str)])


@contextlib.contextmanager
def crash_notes_paused(platform: str | None = None):
    """Windows: no faulthandler notes while a message box waits on its own (the safe-mode question).

    faulthandler notes every exception with an error code, also the ones COM raises and handles itself: a
    message box's input call answering UI Automation logged "Windows fatal exception: code 0x8001010d" at
    safe_mode.py:47 on every start after a crash (PC, 2026-11-18). faulthandler can't be told to skip a code.
    A real crash meanwhile is still caught by SprigCast.exe's crash guard, which writes the dump."""
    import faulthandler

    paused = (platform or sys.platform) == "win32" and faulthandler.is_enabled()
    if paused:
        faulthandler.disable()
    try:
        yield paused
    finally:
        if paused:
            try:
                if _crash_file is not None:
                    faulthandler.enable(file=_crash_file, all_threads=crash_dumps_all_threads())
                else:
                    faulthandler.enable(all_threads=crash_dumps_all_threads())
            except (OSError, RuntimeError, ValueError):
                pass


def crash_notes_off_for_closing(platform: str | None = None) -> bool:
    """Windows: no faulthandler notes from here to the end of the run, once the window has started closing.

    Closing with the window's Close button wrote "Windows fatal exception: code 0x8001010d" at main.py's
    app.exec() on every quit (Dew, 0.7 builds 3 and 4): COM's own handled "can't call out during an input call",
    raised while UI Automation asks the closing window something (see crash_notes_paused). A normal quit then read
    as a crash in crash.log and reports. A real crash while closing is still caught by SprigCast.exe's crash guard,
    which writes the dump. True when the notes were on and are now off."""
    import faulthandler

    if (platform or sys.platform) != "win32" or not faulthandler.is_enabled():
        return False
    faulthandler.disable()
    if _crash_file is not None:
        try:
            _crash_file.write("closing: crash notes off from here (the crash guard still writes a dump)\n")
            _crash_file.flush()
        except (OSError, ValueError):
            pass
    return True


def crash_dumps_all_threads(platform: str | None = None) -> bool:
    """Whether a crash note lists every thread's stack, or only the crashing thread's (Windows).

    On Windows faulthandler writes a note for every exception with an error code, also ones Windows handles
    and carries on from, like 0x8001010d, which COM raises when UI Automation (a screen reader, the PC's
    pop-up sweep) asks the window something during a menu's input call. Listing every thread then reads the
    stacks of threads that are still running; the render thread's changed under it, the note was cut off
    mid-line with "access violation" and SprigCast died (2026-11-17 20:57, live, Heavy test, menu sweep).
    The thread the note is about is the one that's stopped, so reading only its own stack is safe."""
    return (platform or sys.platform) != "win32"


class OffThread(logging.Handler):
    """Hands each line to `target` on a thread of its own. Writing the log on the thread that logged held the whole
    app on the user's MacBook: 7.3 s with Settings open, the render thread inside the file's flush (row 113, SC-E2SLME).
    Now a line costs the caller a queue put; the file can be as slow as it likes.

    Each line's text is made here, on the caller's thread (its arguments may change after), its traceback too;
    `target` adds the time and layout and writes it. flush() waits until everything queued is written."""

    def __init__(self, target: logging.Handler):
        super().__init__()
        self.target = target
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._write, name="log-writer", daemon=True)
        self._thread.start()
        import atexit

        atexit.register(self.close)  # what's queued reaches the file as SprigCast ends

    def handle(self, record: logging.LogRecord):
        """As logging.Handler.handle, without its lock: emit() only copies the line and queues it, and the queue
        is safe across threads. With the lock, the window waited 2,774 ms on it in _start_recording while another
        thread was inside emit() (Windows runner, build 32, Dew row 183)."""
        rv = self.filter(record)
        if isinstance(rv, logging.LogRecord):
            record = rv
        if rv:
            self.emit(record)
        return rv

    def emit(self, record: logging.LogRecord) -> None:
        try:
            import copy

            line = copy.copy(record)
            line.msg, line.args = record.getMessage(), None
            if record.exc_info:
                line.exc_text = record.exc_text or logging.Formatter().formatException(record.exc_info)
                line.exc_info = None
            self._queue.put(line)
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def _write(self) -> None:
        while True:
            item = self._queue.get()
            if item is None:
                return
            if isinstance(item, threading.Event):
                try:
                    self.target.flush()
                finally:
                    item.set()
                continue
            try:
                self.target.handle(item)
            except Exception:  # noqa: BLE001 never let one line stop the writer
                pass

    def flush(self) -> None:
        if self._thread.is_alive():
            done = threading.Event()
            self._queue.put(done)
            done.wait(5.0)

    def close(self) -> None:
        if self._thread.is_alive():
            self._queue.put(None)
            self._thread.join(5.0)
        self.target.close()
        super().close()


class Floods(logging.Filter):
    """The same message more than LIMIT times a minute (an error raised every frame, say) is held back;
    the next one written after that says how many were held. Each kind of problem still shows up, early,
    without one of them filling the log."""

    LIMIT = 10
    WINDOW_S = 60.0

    def __init__(self, clock=time.monotonic):
        super().__init__()
        self._clock = clock
        self._seen: dict[tuple, list] = {}  # (logger, level, message template) -> [window start, count, held]

    def filter(self, record: logging.LogRecord) -> bool:
        key = (record.name, record.levelno, str(record.msg)[:200])
        now = self._clock()
        seen = self._seen.get(key)
        if seen is None or now - seen[0] >= self.WINDOW_S:
            held = seen[2] if seen else 0
            self._seen[key] = [now, 1, 0]
            if held:
                record.sprig_held = held
            if len(self._seen) > 2000:  # a long run: forget the quiet ones
                self._seen = {k: v for k, v in self._seen.items() if now - v[0] < self.WINDOW_S}
            return True
        seen[1] += 1
        if seen[1] <= self.LIMIT:
            return True
        seen[2] += 1
        return False


class LiveFlvQuiet(logging.Filter):
    """FFmpeg's FLV muxer can't go back to write the duration and size into a live stream's header when it closes
    ("Failed to update header with correct duration/filesize"): normal for every stream that stops, so it's logged
    as information, not a warning (PC test 2026-11-20)."""

    NORMAL = (
        ("Failed to update header with correct", "normal when a live stream ends"),
        # Twitch Enhanced Broadcasting sends several video tracks in one FLV on purpose (E-RTMP multitrack)
        ("more than one video stream", "normal for Twitch Enhanced Broadcasting: one track per quality"),
        # The AAC encoder closed with its last few frames (a fraction of a second at the very end) not flushed
        ("frames left in the queue on closing", "normal when a stream or recording stops: the last moment's sound"),
    )

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno == logging.WARNING:
            text = str(record.msg)
            for found, why in self.NORMAL:
                if found in text:
                    record.levelno, record.levelname = logging.INFO, "INFO"
                    record.msg = f"{record.msg} ({why})"
                    break
        return True


class X264KeyQuiet(logging.Filter):
    """x264 turning a keyframe SprigCast lines up across tracks into a plain I picture because its own keyframe
    is near it ("forced frame type (1) at N was changed to frame type (2)"): x264's own keyframe interval still
    gives one every 2 s, so it isn't worth a line each time (1,281 lines, a third of Mikedog151's log, 2026-11-24). The first
    one is logged as information; the rest are counted and left out."""

    FOUND = "forced frame type"

    def __init__(self) -> None:
        super().__init__()
        self.seen = 0

    def filter(self, record: logging.LogRecord) -> bool:
        if self.FOUND not in str(record.msg):
            return True
        self.seen += 1
        if self.seen > 1:
            return False
        record.levelno, record.levelname = logging.INFO, "INFO"
        record.msg = f"{record.msg} (x264 keeps its own keyframes every 2 s; later ones aren't logged)"
        return True


class TlsCloseQuiet(logging.Filter):
    """A place switched off or stopped while live: FFmpeg can't say goodbye on a connection it is already closing
    ("Failed to send close message"). Logged as an ERROR it read like a failure on a normal switch-off (the
    user's stream, 2026-11-28): it is information."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno >= logging.WARNING and "Failed to send close message" in str(record.msg):
            record.levelno, record.levelname = logging.INFO, "INFO"
            record.msg = f"{record.msg} (normal when a place is switched off or the stream stops)"
        return True


class MkvElementQuiet(logging.Filter):
    """A Matroska/WebM file with an element of unknown size inside one of known size: FFmpeg reads past it and the
    file plays, but a looping clip said it as an ERROR on every loop (every 20 s all stream: Zoosie, build 15).
    Information, said once every AGAIN_S per place in the file."""

    AGAIN_S = 600.0

    def __init__(self, clock=time.monotonic):
        super().__init__()
        self._clock = clock
        self._said: dict[str, list] = {}  # message -> [when said, times since]

    def filter(self, record: logging.LogRecord) -> bool:
        text = str(record.msg)
        if "Unknown-sized element" not in text:
            return True
        now = self._clock()
        said = self._said.get(text)
        if said is not None and now - said[0] < self.AGAIN_S:
            said[1] += 1
            return False
        again = said[1] if said else 0
        self._said[text] = [now, 0]
        record.levelno, record.levelname = logging.INFO, "INFO"
        record.msg = (f"{text} (the file plays on; a looping clip reads it again each loop"
                      + (f", {again} times since last said" if again else "") + ")")
        return True


def quiet_live_flv() -> None:
    tls = logging.getLogger("libav.tls")
    if not any(isinstance(f, TlsCloseQuiet) for f in tls.filters):
        tls.addFilter(TlsCloseQuiet())
    for name in ("libav.flv", "libav.aac"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, LiveFlvQuiet) for f in logger.filters):
            logger.addFilter(LiveFlvQuiet())
    x264 = logging.getLogger("libav.libx264")
    if not any(isinstance(f, X264KeyQuiet) for f in x264.filters):
        x264.addFilter(X264KeyQuiet())
    mkv = logging.getLogger("libav.matroska,webm")
    if not any(isinstance(f, MkvElementQuiet) for f in mkv.filters):
        mkv.addFilter(MkvElementQuiet())


class _Formatter(logging.Formatter):
    def formatMessage(self, record: logging.LogRecord) -> str:  # noqa: N802 (logging's name)
        # (Maple, Mac build 21: "phones can find this PC", "this PC's key" in a Mac's log) each system's own word
        # for the machine in the log file too; the message only, never a traceback
        from sprigcast.core.lang import machine_words

        if "PC" in record.message:
            record.message = machine_words(record.message, keys=False)
        return super().formatMessage(record)

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        held = getattr(record, "sprig_held", 0)
        return f"{text} (and {held} more like it held back)" if held else text


def catch_unhandled() -> None:
    """Errors nobody caught (in a button's code, a background thread, Qt itself) go to the log too.
    Without this a windowed app loses them: there is no console to print them to."""
    import sys
    import threading

    errors = logging.getLogger("sprigcast.errors")
    previous = sys.excepthook

    def on_error(kind, value, tb):
        if issubclass(kind, KeyboardInterrupt):
            return previous(kind, value, tb)
        errors.error("unhandled error", exc_info=(kind, value, tb))
        if sys.stderr is not None and previous is not sys.__excepthook__:
            previous(kind, value, tb)

    def on_thread_error(args):
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread is not None else "?"
        errors.error("unhandled error in thread %s", name,
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    def on_unraisable(unraisable):
        errors.warning("ignored error %s: %s", unraisable.err_msg or "in", unraisable.exc_value or unraisable.exc_type)

    sys.excepthook = on_error
    threading.excepthook = on_thread_error
    sys.unraisablehook = on_unraisable
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except Exception:
        return
    qt = logging.getLogger("sprigcast.qt")
    said: set[str] = set()

    def on_qt(kind, _context, message):
        if kind in (QtMsgType.QtDebugMsg, QtMsgType.QtInfoMsg):
            return
        if kind == QtMsgType.QtWarningMsg:  # each Qt warning once a run: some repeat every repaint
            if message in said or len(said) > 300:
                return
            said.add(message)
            qt.warning("%s", message)
        else:
            qt.error("%s", message)

    qInstallMessageHandler(on_qt)


def _version() -> str:
    try:
        from sprigcast import build_label

        return build_label()
    except Exception:
        return "?"


def pc_line() -> str:
    """CPU, threads, memory, OS: one line for the top of a report."""
    import platform

    parts = []
    try:
        from sprigcast.app.optimize import _cpu_name

        name = _cpu_name()
        if name:
            parts.append(name)
    except Exception:
        pass
    parts.append(f"{os.cpu_count() or '?'} threads")
    try:
        import psutil

        parts.append(f"{psutil.virtual_memory().total / 2**30:.0f} GB")
    except Exception:
        pass
    parts.append(f"{platform.system()} {platform.release()}")
    return ", ".join(parts)



_still_writing: list = []  # finished reports' writers, waited for when SprigCast quits so no last line is lost


@atexit.register
def _finish_writing() -> None:
    for writer in _still_writing:
        writer.join(2)


class StreamReport:
    """Writes one stream's report file: the setup, a line per destination every few seconds, the end."""

    def __init__(self, session, collection=None, folder: Path | None = None, clock=time.monotonic,
                 now: datetime | None = None):
        self.session = session
        self.clock = clock
        self._last: dict[int, tuple[float, int, int]] = {}  # id(streamer) -> (time, bytes, frames)
        self._next = 0.0
        self._started = clock()
        self._file = None
        self._process = None  # kept: cpu_percent() measures since its last call on the same object
        try:
            import psutil

            self._process = psutil.Process()
            self._process.cpu_percent()
            psutil.cpu_percent()
        except Exception:
            pass
        folder = folder or log_dir()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            self.path = folder / f"stream {(now or datetime.now()):%Y-%m-%d %H-%M-%S}.txt"
            self._file = open(self.path, "w", encoding="utf-8", buffering=1)  # noqa: SIM115 (open while live)
            self._start_writer()
        except OSError as exc:
            log.warning("no stream report (%s)", exc)
            self.path = None
            return
        self._header(collection)

    def _start_writer(self) -> None:
        """Lines are checked for private data and written on a thread of their own: on the window's thread, a slow
        disk or a busy PC held the window (PC 2026-11-21, a 1.5 s stall went through these writes)."""
        self._lines: queue.SimpleQueue = queue.SimpleQueue()
        self._writer = threading.Thread(target=self._write_lines, name="sprigcast-stream-report", daemon=True)
        self._writer.start()

    def _preset_words(self, enc) -> str:
        """The preset and tuning the streams' encoders really use: an x264 stream showed NVENC's "preset p2, tuning
        hq" (Mikedog151, 2026-11-24). One entry per kind of encoder in use."""
        from sprigcast.output.recorder import family, video_options

        words = []
        for codec in dict.fromkeys(str(getattr(st, "codec", "") or "") for _, st in self.session.streamers):
            if not codec:
                continue
            try:
                opts = video_options(codec, enc, 1000)
            except Exception:  # noqa: BLE001 (a report line is never worth stopping for)
                opts = {}
            parts = [f"preset {opts['preset']}"] if opts.get("preset") else []
            if opts.get("tune"):
                parts.append(f"tuning {opts['tune']}")
            words.append(f"{family(codec) or codec} " + ", ".join(parts) if parts else codec)
        return "; ".join(words) or f"preset {enc.preset}, tuning {enc.tuning}"

    def _write(self, text: str) -> None:
        if self._file is None:
            return
        redactors = [r for _, st in self.session.streamers if (r := getattr(st, "redact", None))]
        self._lines.put((text, redactors))

    def _write_lines(self) -> None:
        file = self._file
        while True:
            got = self._lines.get()
            if got is None:
                break
            text, redactors = got
            try:
                for redact in redactors:
                    text = redact(text)
                text = privacy.scrub(text)
                file.write(text + "\n")
            except Exception:  # noqa: BLE001 (a line lost, never the report)
                pass
        try:
            file.close()
        except OSError:
            pass

    def _header(self, collection) -> None:
        from sprigcast.output.recorder import codec_label

        self._write(f"SprigCast {_version()} stream report, {datetime.now():%Y-%m-%d %H:%M:%S}")
        from sprigcast.core.systems import MACHINE

        self._write(f"{MACHINE[:1].upper() + MACHINE[1:]}: {pc_line()}")  # "PC:", "Mac:" or "Computer:"
        shared = getattr(self.session, "shared", [])
        if collection is not None:
            enc = collection.stream_encoder
            self._write(f"Stream encoder settings: {enc.rate_control}, {self._preset_words(enc)}, "
                        f"B-frames {enc.b_frames}, look-ahead {enc.lookahead}, multipass {enc.multipass}, "
                        f"keyframes every {enc.keyint_sec or 2} s, steady bitrate {'on' if enc.steady_bitrate else 'off'}, "
                        f"audio {enc.audio_kbps} kbps")
        # Places that send another's packets count too: Twitch Enhanced's qualities are shared by the places that
        # link to them and aren't in session.shared ("0 shared encoder(s)" with four places sharing, 2026-11-27).
        sharing = {id(e) for e in shared} | {id(st.shared) for _, st in self.session.streamers if hasattr(st, "shared")}
        self._write(f"{len(self.session.streamers)} destination(s), {len(sharing)} shared encoder(s)")
        for canvas_id, st in self.session.streamers:
            sharing = " (sharing an encoder)" if hasattr(st, "shared") else ""
            auto = " auto-bitrate" if getattr(st, "autopilot", None) is not None else ""
            codec = getattr(st, "codec", None)
            self._write(f"  {st.name}: canvas {canvas_id}, {getattr(st, 'out_width', '?')}x"
                        f"{getattr(st, 'out_height', '?')} @ {getattr(st, 'fps', '?')} fps, "
                        f"{getattr(st, 'bitrate_kbps', '?')} kbps{auto}, "
                        f"{codec_label(codec) if codec else '?'}{sharing}")
        from sprigcast.app.tester_report import capture_lines

        for line in capture_lines():
            self._write(line)
        self._write("")
        self._write("time   destination: status, kbps sent (last 5 s / average), frames, dropped, backlog, "
                    "auto-pilot, encode ms, network wait")

    def tick(self, render_stats=None) -> None:
        """Call about once a second; writes a line per destination every EVERY_S seconds."""
        now = self.clock()
        if self._file is None or now < self._next:
            return
        self._next = now + EVERY_S
        t = now - self._started
        stamp = f"{int(t) // 60:3d}:{int(t) % 60:02d}"
        for _, st in self.session.streamers:
            last_t, last_b, last_f = self._last.get(id(st), (self._started, 0, 0))
            sent, frames = st.bytes_out, st.frames
            span = max(1e-6, now - last_t)
            kbps = (sent - last_b) * 8 / 1000 / span
            average = sent * 8 / 1000 / max(1e-6, now - self._started)
            self._last[id(st)] = (now, sent, frames)
            stats = st.stats() if hasattr(st, "stats") else {}
            pilot = getattr(st, "autopilot", None)
            pilot_text = f"{pilot.current_kbps}" if pilot is not None else "off"
            status = "live" if st.connected else getattr(st, "waiting_text", lambda: st.status)()
            # A link that still says connected but sends nothing (owner, build 19: a dead TikTok link read "live,
            # 0 kbps, network 0%" for the rest of the stream): say how long nothing went out.
            moving = self.__dict__.setdefault("_moving", {})
            if sent != last_b or frames != last_f or id(st) not in moving:
                moving[id(st)] = now
            idle = now - moving[id(st)]
            if st.connected and idle >= 2 * EVERY_S - 0.5:
                status = f"connected, but nothing sent for {idle:.0f} s"
            self._write(f"{stamp}  {st.name}: {status}, {kbps:.0f} / {average:.0f} kbps, "
                        f"{frames} frames (+{frames - last_f}), {st.dropped} dropped, "
                        f"backlog {stats.get('backlog_s', 0.0):.2f} s, auto-pilot {pilot_text}, "
                        f"encode {stats.get('encode_ms', 0.0):.1f} ms, network {stats.get('network_pct', 0.0):.0f}%"
                        + (f" (sending {stats['sending_pct']:.0f}%)" if "sending_pct" in stats else ""))
        extra = []
        if render_stats is not None:
            # Since this stream started: the engine counts from the app's start, so the report said thousands of
            # late ticks for a 3-minute stream (Maple, Mac build 9).
            late = int(render_stats.dropped_ticks)
            base = self.__dict__.setdefault("_late_base", late)
            extra.append(f"render {render_stats.fps:.0f} fps, {render_stats.render_ms:.1f} ms, "
                         f"{max(0, late - base)} late ticks")
        try:
            import psutil

            from sprigcast.app.resources import memory_text

            proc = self._process
            whole = self._computer_cpu(psutil)
            extra.append(f"SprigCast {memory_text(proc)}, "
                         f"CPU {proc.cpu_percent() / (os.cpu_count() or 1):.0f}% of the computer"
                         + (f", computer CPU {whole:.0f}%" if whole is not None else ""))
        except Exception:
            pass
        if extra:
            self._write(f"{stamp}  " + "; ".join(extra))

    def _computer_cpu(self, psutil) -> float | None:
        """The whole computer's CPU use since the last line, from its own times: psutil.cpu_percent() measures from
        whoever called it last (the meter, a second ago or less), and said "PC CPU 0%" next to "CPU 6%" for
        SprigCast alone (Maple, Mac build 9)."""
        now = psutil.cpu_times()
        then, self._cpu_then = getattr(self, "_cpu_then", None), now
        if then is None:
            return None  # (the first line: nothing to measure from yet)
        total = sum(now) - sum(then)
        idle = (getattr(now, "idle", 0.0) + getattr(now, "iowait", 0.0)) - \
            (getattr(then, "idle", 0.0) + getattr(then, "iowait", 0.0))
        return max(0.0, min(100.0, 100.0 * (1.0 - idle / total))) if total > 0 else 0.0

    def finish(self, summaries: list[str]) -> None:
        self._write("")
        self._write(f"Ended after {self.clock() - self._started:.0f} s.")
        for line in summaries:
            self._write(line)
        if self._file is not None:
            self._lines.put(None)  # the writer closes the file once every line is written
            self._file = None  # (not waited for here: joining it held the window 1.4 s at End Stream, Mike build 11)
            _still_writing[:] = [w for w in _still_writing if w.is_alive()] + [self._writer]

    def wait_written(self, timeout: float = 5.0) -> None:
        """Every line is in the file (a worker about to read it). Not on the window's thread."""
        writer = getattr(self, "_writer", None)
        if writer is not None:
            writer.join(timeout)
