"""Display and window capture through Windows Graphics Capture.

Each source runs a small supervisor thread. It starts a capture session, and if the session ends
(the window closed, the game restarted, the display changed) it tries again every two seconds,
so a source recovers on its own without the user touching anything.

With the native engine (SPRIGCAST_ENGINE=native, docs/native-engine.md "Capture") the engine captures on its own
graphics device and copies each picture on the card: the supervisor only finds the target and watches how it goes,
and no picture passes through Python. When the engine can't (an older Windows, the engine stopped) it falls back to
the `windows-capture` package, as without the engine. SPRIGCAST_NO_NATIVE_CAPTURE_VIDEO=1 always uses the package.

The engine's captures run in the capture helper (app/capture_helper.py, docs/native-engine.md "Capture helper") when
it is there: Windows keeps about one picture of graphics memory per capture started until the program that started
it ends, and the helper can be ended. So a source asleep ends its capture there, and the helper ends once nothing
is captured. When the helper can't, the engine captures itself (SPRIGCAST_CAPTURE_IN_ENGINE=1 always).
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from typing import Any

import numpy as np

from sprigcast import sprigcore
from sprigcast.app import capture_helper
from sprigcast.core.mailbox import FrameRing
from sprigcast.core.source import Source, register
from sprigcast.sources import mac_screen, wayland_screen, x11_enum

log = logging.getLogger(__name__)
_X11_OPENING = threading.Lock()  # x11grab's set-up isn't safe from two threads at once (_grab_x11)

RETRY_SECONDS = 2.0
QUICK_RETRY_SECONDS = 0.25  # just after a target closed: looked for again this often, QUICK_TRIES times
QUICK_TRIES = 8  # (a game or window that reopens came back 2.4 s later, waiting the full RETRY_SECONDS: PC 2026-11-19)
ENGINE_AGAIN_SECONDS = 60.0  # a source the engine refused tries the engine again after this (one slow start)
LINK_SECONDS = 5.0  # an engine capture nothing took up in this long: the engine isn't drawing, capture in Python
CARD_SECONDS = 3.0  # a new source waits this long for the engine to say which card it is on (the helper needs it)
_PACING_OK: bool | None = None  # does this Windows take minimum_update_interval? None until a capture tried


class CaptureRate:
    """How many new pictures a capture delivers a second, for the log (Dew, build 16 game test: nothing said whether
    the game looked smooth on stream). Looked at each minute; said after the first minute, then every SAY_S, as
    "N new pictures a second (least N, most N in a minute); each shown about N times at the canvas's N fps". A
    still window delivers few and that is fine: the line only tells, it never acts. SPRIGCAST_NO_CAPTURE_RATE_LINE=1
    says nothing."""

    LOOK_S = 60.0
    SAY_S = 600.0
    CHANGE_S = 10.0  # one picture this often is looked at for what changed in it (a few ms at 1080p)
    SMALL = 0.01

    def __init__(self, name: str, how: str, canvas_fps: float, now: float | None = None) -> None:
        self.name, self.how, self.canvas_fps = name, how, float(canvas_fps or 60)
        now = time.monotonic() if now is None else now
        self.start = self.looked = self.said = now
        self.frames_said: int | None = None
        self.frames_looked: int | None = None
        self.same_said = 0
        self.minutes: list[float] = []
        self.first = True
        self._change_at = now
        self._looks = self._small = 0
        self._small_box: tuple[int, int, int, int] | None = None
        self.off = os.environ.get("SPRIGCAST_NO_CAPTURE_RATE_LINE", "0") not in ("", "0")

    def wants_change(self, now: float | None = None) -> bool:
        """Whether the next picture should be looked at for what changed in it (pictures Python reads only)."""
        now = time.monotonic() if now is None else now
        return not self.off and now - self._change_at >= self.CHANGE_S

    def changed(self, box: tuple[int, int, int, int], width: int, height: int, now: float | None = None) -> None:
        """What changed in a new picture of width x height. A screen that looks still and yet brings new pictures had
        a blinking text cursor on it (Lichen, build 17: two screenshots 1 s apart, one blink, were the same)."""
        self._change_at = time.monotonic() if now is None else now
        self._looks += 1
        if box[2] * box[3] < self.SMALL * width * height:
            self._small += 1
            self._small_box = box

    def feed(self, frames: int, now: float | None = None, same: int = 0) -> str | None:
        """The capture's picture count now (and how many came that were the same as the one before, not counted in
        it); the line, when one is due (also logged)."""
        if self.off:
            return None
        now = time.monotonic() if now is None else now
        if self.frames_looked is None or frames < self.frames_looked:  # the first count, or a new capture
            self.frames_looked = self.frames_said = frames
            self.same_said = same
            self.looked = self.said = now
            return None
        if now - self.looked < self.LOOK_S:
            return None
        self.minutes.append((frames - self.frames_looked) / (now - self.looked))
        self.frames_looked, self.looked = frames, now
        if not (self.first or now - self.said >= self.SAY_S):
            return None
        span = now - self.said
        rate = (frames - self.frames_said) / span if span > 0 else 0.0
        shown = self.canvas_fps / rate if rate > 0 else 0.0
        line = (f"{self.name}: the last {span / 60:.0f} min, {rate:.1f} new pictures a second "
                f"(least {min(self.minutes):.1f}, most {max(self.minutes):.1f} in a minute), {self.how}; "
                + (f"each shown about {shown:.1f} times at the canvas's {self.canvas_fps:.0f} fps" if rate > 0
                   else "nothing new (a still or covered window)")
                + (f"; {same - self.same_said} more were the same as the one before and weren't drawn again"
                   if same > self.same_said else ""))
        if self._small_box is not None:
            x, y, wide, high = self._small_box
            line += (f"; {self._small} of {self._looks} new ones looked at changed in one small spot only "
                     f"(the last {wide}x{high} at {x},{y})")
        self._looks = self._small = 0
        self._small_box = None
        self.same_said = same
        log.info("capture: %s", line)
        self.first = False
        self.said, self.frames_said, self.minutes = now, frames, []
        return line


def _paced(ok: bool, error: Exception | None = None) -> None:
    global _PACING_OK
    if _PACING_OK is None:
        _PACING_OK = ok
        log.info("capture: Windows %s the picture rate limit%s", "takes" if ok else "doesn't take",
                 f" ({error})" if error is not None else "")


def _load_backend():
    """Import windows-capture lazily so the app still starts on machines without it."""
    from sprigcast.core import lazy_cv2

    lazy_cv2.install()  # windows-capture imports OpenCV but never needs it here: don't load 90 MB for nothing
    try:
        from windows_capture import WindowsCapture
    except ImportError as exc:
        from sprigcast.core import systems

        if systems.is_linux() or systems.is_mac():
            raise RuntimeError(systems.not_yet("Screen, window and game capture")) from exc
        raise RuntimeError("unavailable: needs Windows 10 1903+ (windows-capture)") from exc
    return WindowsCapture


class _CaptureSource(Source):
    channel_order = "BGRA"  # Windows Graphics Capture delivers BGRA; the compositor swizzles on the GPU
    shrink = 1.0  # a Mac screen: shown at most this part of its size (set_shrink), captured that small
    sleeps = True  # a capture session restarts in a moment, and a hidden one costs a copy per frame

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frames = FrameRing()
        self._size = (0, 0)
        self._stop = threading.Event()
        self._restart = threading.Event()
        self._thread: threading.Thread | None = None
        self.status = "starting"
        self._engine_target: sprigcore.CaptureTarget | None = None  # the engine captures it (render thread links it)
        self._engine_refused = False  # the engine couldn't: the package captures it (ENGINE_AGAIN_SECONDS)
        self._engine_refused_at = 0.0
        self._feed: capture_helper.Feed | None = None  # the capture helper captures it (the engine takes its block)
        self._helper_refused = False  # the helper couldn't: the engine captures it itself (ENGINE_AGAIN_SECONDS)
        self._helper_refused_at = 0.0
        self._cleared = False  # the window closed: show nothing (once), not its last picture, until it's back
        self._follow: tuple[int, int] | None = None  # (window, display) of a window captured with its pop-ups
        self._serial = 0
        self._asleep = False  # sleep() said so: a Wayland share with no kept answer is held, not ended
        self._rate: CaptureRate | None = None  # for pictures handed over by _hand()
        self._new = self._same = 0  # how many of them were new, and the same as the one before
        self._held: tuple[tuple, wayland_screen.Share] | None = None  # (kind, cursor, pick), the open share
        # Wayland: the share that was canceled (kind, cursor, pick) and what was said. It isn't asked again until
        # the leaf asks (double-click bumps "pick"): hidden and shown again, it asked by itself (0.6 test build 9).
        self._declined: tuple[tuple, str] | None = None

    # Subclasses say what to capture. Return None when the target is not available right now.
    def _target(self) -> dict[str, Any] | None:
        raise NotImplementedError

    def _should_retarget(self) -> bool:
        """Checked while capturing: True starts over on a new target (a game capture's next game)."""
        return False

    def start(self) -> None:
        """A new supervisor with its own stop flag. Never waits for one still winding down after sleep(): it
        stops by its own flag (a bloom switched straight back used to wait here, on the render thread)."""
        if self._thread is not None and self._thread.is_alive() and not self._stop.is_set():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._supervise, args=(self._stop,), name=f"capture-{self.id}",
                                        daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._asleep = False
        self._stop.set()
        self._restart.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
        self._let_go_held()

    def _let_go_held(self) -> None:
        held, self._held = self._held, None
        if held is not None:
            held[1].close()

    def sleep(self) -> None:
        self._asleep = True
        self._stop.set()  # the supervisor ends the session on its own; don't wait for it here
        self._restart.set()
        self._frames = FrameRing()  # let the frame buffers go
        self.status = "paused (not on screen)"

    def wake(self) -> None:
        self._asleep = False
        self.status = "starting"
        self.start()

    def update(self, settings: dict[str, Any]) -> None:
        changed = settings != self.settings
        super().update(settings)
        if changed:
            self._restart.set()  # end the current session; the supervisor starts a new one

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    _next_due = 0.0

    def _due(self) -> bool:
        """With fps_limit set, keep at most that many frames a second (a 144 fps game costs a 60 fps copy)."""
        limit = float(self.settings.get("fps_limit", 0) or 0)
        if limit <= 0:
            return True
        now = time.monotonic()
        step = 1.0 / limit
        if now < self._next_due - step * 0.25:  # a little slack, so 60 on a 60 Hz game doesn't drop to 30
            return False
        # steady on the grid while frames keep up; a frame looked at late is owed up to 0.7 of a step. Starting the
        # grid over from it made the next one, looked at on time, "too soon" (native/core/src/capture_pace.h)
        self._next_due = max(self._next_due, now - 0.7 * step) + step
        return True

    def video_frame(self) -> np.ndarray | None:
        target = self._engine_target or self._feed
        if target is not None and target.linked:  # captured by the engine: read back for a picture Python needs
            return target.read()
        frame = self._frames.take()
        if frame is not None or not self._cleared:
            self._cleared = self._cleared and frame is None  # back before anything was shown: nothing to clear
            return frame
        self._cleared = False
        return np.zeros((2, 2, 4), dtype=np.uint8)  # see-through: nothing, as the window is gone

    def _hand(self, picture: np.ndarray, how: str) -> None:
        """Capture thread: a picture read here (not by the engine) for the render thread. One that is the very same
        as the last isn't drawn again: X11 hands over a still screen 60 times a second, and a Wayland desktop may share
        it again whenever anything on it draws, SprigCast's own preview too (Lichen, build 16 in an Ubuntu VM: 60% of
        a core, 8 to 9 redraws a second with nothing moving). SPRIGCAST_SAME_SCREENS=1: drawn again, as before."""
        if os.environ.get("SPRIGCAST_SAME_SCREENS", "0") not in ("", "0"):
            self._frames.put(picture)
            return
        if self._rate is None or self._rate.how != how:
            self._rate = CaptureRate(self.id, how, self.canvas_fps)
        box = self._frames.changed(picture) if self._rate.wants_change() else None
        if self._frames.put_new(picture):
            self._new += 1
        else:
            self._same += 1
        if box is not None:
            self._rate.changed(box, picture.shape[1], picture.shape[0])
        self._rate.feed(self._new, same=self._same)

    def _closed(self) -> None:
        """Its window (or display) went: the item shows nothing until it's back, not a stale last picture
        (PC 2026-11-20: a closed window's last picture stayed for good)."""
        if self.status == "target closed, retrying":
            return
        self.status = "target closed, retrying"
        self._frames = FrameRing()
        self._cleared = True
        log.info("%s: its window closed; nothing shows until it's back", self.id)

    @property
    def engine_player(self) -> sprigcore.CaptureTarget | capture_helper.Feed | None:
        """What the engine captures for this source, or the capture helper's feed it takes the pictures from
        (render/engine.py hands it over): the render thread then only calls :meth:`engine_tick`."""
        target = self._engine_target
        if target is not None:
            return target
        feed = self._feed
        return feed if feed is not None and feed.told else None

    def _what(self, window: int) -> str:
        """How this capture reads, for the capture rate line: "game capture, a window, Windows Graphics Capture"."""
        kind = str(getattr(self, "kind", "") or "capture").replace("_", " ")
        return f"{kind}, {'a window' if window else 'a display'}, Windows Graphics Capture"

    def engine_tick(self) -> None:
        """Render thread, on a tick the engine showed the picture itself: nothing to do (the supervisor keeps the
        status and size)."""

    @property
    def engine_shows(self) -> bool:
        """The engine captures it and has shown a picture of it since it (re)started. A bloom switch waiting for
        this source goes by this, so no picture has to be read back from the card just to
        end the wait (PC soak 2026-11-19: that read-back and copy held a switch frame 22 to 130 ms)."""
        target = self._engine_target or self._feed
        if target is None or not target.linked:
            return False
        state, width, _height, shown = target.state()
        return state == sprigcore.SCREEN_RUNNING and width > 0 and shown > 0

    # The renderer sets this to the fastest canvas's frame rate: more pictures than that are never shown.
    canvas_fps = 60

    def _min_interval_ms(self) -> int:
        """The least time between two pictures worth asking Windows for (a little under one frame)."""
        limit = float(self.settings.get("fps_limit", 0) or 0)
        fps = min(limit, float(self.canvas_fps)) if limit > 0 else float(self.canvas_fps)
        return max(1, int(900 / fps)) if fps > 0 else 0

    # Capture thread -------------------------------------------------------------

    def _on_frame(self, frame) -> None:
        if not self._due():
            return  # over the frame-rate limit: skip the copy altogether
        # frame.frame_buffer is a view into memory the capture library reuses, and its rows may be
        # padded, so copy it (into one of three reused buffers) before handing it to the render thread.
        picture = frame.frame_buffer
        if self._follow is not None:  # a window with its pop-ups: the display, cut to where the window is
            box = window_box(*self._follow, int(frame.width), int(frame.height))
            if box is None:
                return  # minimized or off this display: the last picture stays
            left, top, right, bottom = box
            picture = picture[top:bottom, left:right]
        self._size = (int(picture.shape[1]), int(picture.shape[0]))
        self._hand(picture, "read by Python")

    def _engine_flags(self) -> int:
        flags = sprigcore.SCREEN_CURSOR if self.settings.get("cursor", True) else 0
        if self.settings.get("border", False) is not False:
            flags |= sprigcore.SCREEN_BORDER
        if self.channel_order == "BGRX":
            flags |= sprigcore.SCREEN_OPAQUE
        return flags

    def _engine_interval_ms(self) -> int:
        """At most one picture this often: the canvas's rate, or fps_limit when it is lower."""
        limit = float(self.settings.get("fps_limit", 0) or 0)
        fps = min(limit, float(self.canvas_fps)) if limit > 0 else float(self.canvas_fps)
        return max(1, int(1000 / fps)) if fps > 0 else 0

    def _in_engine(self, target: dict[str, Any], stop: threading.Event) -> str:
        """Capture ``target`` in the engine until it ends: "ended" (the window closed: find it again), "refused"
        (the engine can't: use the package) or "stopped" (stop, restart or a new target)."""
        window = int(target.get("window_hwnd") or 0)
        monitor = int(target.get("display_handle") or 0) or (
            0 if window else _monitor_handle(int(target.get("monitor_index", 1))))
        if not window and not monitor:
            self.status = "waiting for target"
            return "ended"
        self._serial += 1
        made = sprigcore.CaptureTarget(window=window, monitor=monitor, flags=self._engine_flags(),
                                       interval_ms=self._engine_interval_ms(), serial=self._serial)
        self._engine_target = made
        began = time.monotonic()
        rate = CaptureRate(self.id, f"captured by the engine ({self._what(window)})", self.canvas_fps, began)
        try:
            while not (stop.is_set() or self._restart.is_set() or self._should_retarget()):
                state, width, height, frames = made.state()
                if state == sprigcore.SCREEN_RUNNING:
                    rate.feed(frames)
                    if self.status != "capturing" and not self.status.startswith("capturing "):
                        self.status = "capturing"
                    if width > 0 and height > 0:
                        self._size = (width, height)
                elif state == sprigcore.SCREEN_ENDED:
                    return "ended"
                elif state == sprigcore.SCREEN_REFUSED:
                    log.info("%s: the engine can't capture here; windows-capture does", self.id)
                    return "refused"
                elif state == sprigcore.SCREEN_NONE and not made.linked and time.monotonic() - began > LINK_SECONDS:
                    log.info("%s: the engine isn't drawing; windows-capture captures it", self.id)
                    return "refused"
                self._restart.wait(0.2)
            return "stopped"
        finally:
            self._engine_target = None

    def _use_helper(self, began: float) -> bool:
        """This capture goes to the capture helper. A source just started waits a moment for the engine to say
        which card it draws on (False meanwhile is never returned: it waits here, on the supervisor's thread)."""
        helper = capture_helper.HELPER
        if self._helper_refused and time.monotonic() - self._helper_refused_at >= ENGINE_AGAIN_SECONDS:
            self._helper_refused = False
        if self._helper_refused or not helper.wanted():
            return False
        while helper.card is None and time.monotonic() - began < CARD_SECONDS and not self._restart.is_set():
            self._restart.wait(0.05)
        return helper.usable()

    def _in_helper(self, target: dict[str, Any], stop: threading.Event) -> str:
        """Capture ``target`` in the capture helper until it ends: "ended" (the window closed, or the helper went:
        find it again), "refused" (the helper can't: the engine captures), "unlinked" (the engine isn't drawing:
        the package captures) or "stopped" (stop, restart or a new target)."""
        window = int(target.get("window_hwnd") or 0)
        monitor = int(target.get("display_handle") or 0) or (
            0 if window else _monitor_handle(int(target.get("monitor_index", 1))))
        if not window and not monitor:
            self.status = "waiting for target"
            return "ended"
        feed = capture_helper.HELPER.start(window, monitor, self._engine_flags(), self._engine_interval_ms())
        if feed is None:
            return "refused"
        self._feed = feed
        began = time.monotonic()
        rate = CaptureRate(self.id, f"captured by the capture helper ({self._what(window)})", self.canvas_fps, began)
        try:
            while not (stop.is_set() or self._restart.is_set() or self._should_retarget()):
                state, width, height, frames = feed.state()
                if state == sprigcore.SCREEN_RUNNING:
                    rate.feed(frames)
                    if self.status != "capturing" and not self.status.startswith("capturing "):
                        self.status = "capturing"
                    if width > 0 and height > 0:
                        self._size = (width, height)
                elif state == sprigcore.SCREEN_ENDED:
                    return "ended"
                elif state == sprigcore.SCREEN_REFUSED:
                    log.info("%s: the capture helper can't capture here; the engine does", self.id)
                    return "refused"
                if not feed.linked and time.monotonic() - began > LINK_SECONDS:
                    if state == sprigcore.SCREEN_NONE:
                        log.info("%s: the capture helper didn't answer; the engine captures it", self.id)
                        return "refused"
                    log.info("%s: the engine isn't drawing; windows-capture captures it", self.id)
                    return "unlinked"
                self._restart.wait(0.05 if state in (sprigcore.SCREEN_NONE, sprigcore.SCREEN_STARTING) else 0.2)
            return "stopped"
        finally:
            self._feed = None
            capture_helper.HELPER.stop(feed)

    def _supervise(self, stop: threading.Event | None = None) -> None:
        stop = stop or self._stop
        if x11_enum.here():
            self._supervise_x11(stop)
            return
        if mac_screen.here():
            self._supervise_mac(stop)
            return
        began = time.monotonic()
        windows_capture_cls = None
        quick = 0  # quick looks left after a target closed
        while not stop.is_set():
            self._restart.clear()
            target = self._target()
            if target is None:
                self.status = "waiting for target"
                self._restart.wait(QUICK_RETRY_SECONDS if quick > 0 else RETRY_SECONDS)
                quick = max(0, quick - 1)
                continue
            if self._engine_refused and time.monotonic() - self._engine_refused_at >= ENGINE_AGAIN_SECONDS:
                self._engine_refused = False  # one slow start doesn't keep this source off the engine for good
            if not self._engine_refused and sprigcore.use_native_capture():
                helped = self._use_helper(began)
                outcome = self._in_helper(target, stop) if helped else self._in_engine(target, stop)
                if helped and outcome == "refused":
                    self._helper_refused, self._helper_refused_at = True, time.monotonic()
                elif outcome in ("refused", "unlinked"):
                    self._engine_refused, self._engine_refused_at = True, time.monotonic()
                elif outcome == "ended" and not (stop.is_set() or self._restart.is_set()):
                    if self.status == "capturing" or self.status.startswith("capturing "):
                        self._closed()
                        quick = QUICK_TRIES
                    self._restart.wait(QUICK_RETRY_SECONDS if quick > 0 else RETRY_SECONDS)
                    quick = max(0, quick - 1)
                else:
                    quick = 0
                continue
            if windows_capture_cls is None:
                try:
                    windows_capture_cls = _load_backend()
                except RuntimeError as exc:
                    self.status = str(exc)
                    log.warning("%s: %s", self.id, exc)
                    return
            ended = threading.Event()

            def on_frame_arrived(frame, control):
                if stop.is_set() or self._restart.is_set():
                    control.stop()
                    return
                self._on_frame(frame)

            def on_closed(ended=ended):  # this capture's own: a late close of the last one mustn't end the next
                ended.set()

            # Hide the yellow capture border by default. Windows 10 does not allow that, so if
            # starting with border=False fails, try once more with the Windows default.
            border = self.settings.get("border", False)
            borders = [border, None] if border is False else [border]
            # Ask Windows for no more pictures than are used (Windows 11 24H2+). Each picture it hands over is
            # copied from the graphics card first, used or not: a 240 fps game copied 240 a second for a 60 fps
            # canvas. Older Windows refuses the setting: then without it, and _due() skips the extras.
            interval = self._min_interval_ms()
            paces = [interval, None] if interval and _PACING_OK is not False else [None]
            attempts = [(b, p) for p in paces for b in borders]
            control, error = None, None
            for draw_border, pace in attempts:
                try:
                    capture = windows_capture_cls(
                        cursor_capture=bool(self.settings.get("cursor", True)), draw_border=draw_border,
                        **({"minimum_update_interval": pace} if pace else {}), **_package_target(target)
                    )
                    capture.event(on_frame_arrived)
                    capture.event(on_closed)
                    control = capture.start_free_threaded()
                    if pace:
                        _paced(True)
                    elif interval and _PACING_OK is None and error is not None:
                        _paced(False, error)  # it only started without the setting
                    break
                except Exception as exc:  # target vanished, border not supported, access denied, ...
                    error = exc
            if control is None:
                self.status = f"error: {error}"
                log.info("%s: capture failed to start: %s", self.id, error)
                self._restart.wait(RETRY_SECONDS)
                continue
            self.status = "capturing"

            while not (stop.is_set() or self._restart.is_set() or ended.is_set() or control.is_finished()
                       or self._should_retarget()):
                self._restart.wait(0.2)
            try:
                control.stop()
            except Exception:
                pass
            if ended.is_set() and not (stop.is_set() or self._restart.is_set()):
                self._closed()
                quick = QUICK_TRIES
                time.sleep(QUICK_RETRY_SECONDS)


    # Linux (X11) --------------------------------------------------------------------------

    def _supervise_x11(self, stop: threading.Event) -> None:
        """Linux: FFmpeg's x11grab (in the PyAV SprigCast ships) reads the screen or one window as X11 draws it.
        Found again every RETRY_SECONDS when it isn't there (a window closed and opened again)."""
        if wayland_screen.session():
            self._supervise_wayland(stop)
            return
        if not x11_enum.supported():
            self.status = "unavailable: screen capture needs an X11 or Wayland desktop"
            return
        told = None
        while not stop.is_set():
            self._restart.clear()
            target = self._target()
            if target is None:
                self.status = "waiting for target"
                self._restart.wait(RETRY_SECONDS)
                continue
            try:
                self._grab_x11(target, stop)
                told = None
            except Exception as exc:  # noqa: BLE001 (the window closed, the screen changed)
                if str(exc) != told:
                    told = str(exc)
                    log.info("%s: X11 capture stopped: %s", self.id, exc)
            if not (stop.is_set() or self._restart.is_set()):
                self._closed()
                self.status = "waiting for target"
                self._restart.wait(QUICK_RETRY_SECONDS * 4)

    def _grab_x11(self, target: dict[str, Any], stop: threading.Event) -> None:
        import av

        display = os.environ.get("DISPLAY", ":0")
        fps = max(1, min(60, int(float(self.settings.get("fps_limit", 0) or 0) or self.canvas_fps or 30)))
        options = {"framerate": str(fps), "draw_mouse": "1" if self.settings.get("cursor", True) else "0"}
        if "x11_window" in target:
            options["window_id"] = str(int(target["x11_window"]))
            url = display
        else:
            x, y, width, height = target["x11_box"]
            options["video_size"] = f"{width}x{height}"
            url = f"{display}+{x},{y}"
        # One x11grab opens at a time: two Display/Window capture leaves starting together opened theirs at the same
        # moment and FFmpeg's X11 set-up aborted the whole program (CI, two leaves in one test, 2026-12-02).
        with _X11_OPENING:
            container = av.open(url, format="x11grab", options=options)
        try:
            stream = container.streams.video[0]
            self.status = f"capturing {stream.codec_context.width}x{stream.codec_context.height} @ {fps}"
            for packet in _x11_packets(container, stream):
                if stop.is_set() or self._restart.is_set():
                    return
                for frame in packet.decode():
                    if not self._due():
                        continue
                    self._hand(bgrx_picture(frame), "read from X11")
                    self._size = (frame.width, frame.height)
        finally:
            container.close()


    # Linux (Wayland) ----------------------------------------------------------------------

    def _supervise_wayland(self, stop: threading.Event) -> None:
        """Wayland: the desktop asks which screen or window to share (once: its answer is kept per leaf), then
        SprigCastPipeWire reads the stream. A canceled question waits for the leaf to ask again (double-click)."""
        problem = wayland_screen.helper_problem()
        if problem:
            self.status = f"unavailable: {problem}"
            return
        while not stop.is_set():
            self._restart.clear()
            target = self._target()
            if target is None or "wayland" not in target:
                self.status = "waiting for target"
                self._restart.wait(RETRY_SECONDS)
                continue
            key = (int(target["wayland"]), bool(self.settings.get("cursor", True)),
                   int(self.settings.get("pick", 0) or 0))
            declined = self._declined
            if declined is not None and declined[0] == key:
                said = declined[1]  # canceled before (maybe before a bloom switch): wait for the leaf to ask
            else:
                self._declined = None
                said = self._grab_wayland(target, stop)
                if stop.is_set() or self._restart.is_set():
                    continue
            if said not in (wayland_screen.CANCELLED, wayland_screen.REFUSED):
                self._closed()
            else:
                self._declined = (key, said)
                self.status = said
                while not (stop.is_set() or self._restart.is_set()):
                    self._restart.wait(RETRY_SECONDS)  # until the leaf asks again
                continue
            if said:
                log.info("%s: screen share ended: %s", self.id, said)
            self.status = "waiting for target"
            self._restart.wait(QUICK_RETRY_SECONDS * 4)

    def _grab_wayland(self, target: dict[str, Any], stop: threading.Event) -> str:
        """Share until stopped or the stream ends; returns why it ended ("" when stopped)."""
        pick = int(self.settings.get("pick", 0) or 0)
        token = wayland_screen.restore_token(self.id, pick)
        key = (int(target["wayland"]), bool(self.settings.get("cursor", True)), pick)
        held, self._held = self._held, None
        if held is not None and held[0] == key:
            # Shown again: the share held while it was hidden goes on. Ended and asked again, the question came
            # back on every bloom switch when "Remember" was left off, and GNOME's portal crashed 7 times in 50
            # switches (Ubuntu test PC, build 47).
            try:
                fd, node = held[1].reopen()
                log.info("%s: screen share picks up where it was (no new question)", self.id)
                return self._read_wayland(held[1], fd, node, key, token, stop)
            except Exception as exc:  # noqa: BLE001 (the desktop ended it meanwhile)
                log.info("%s: the held screen share has ended (%s); asking again", self.id, exc)
                held[1].close()
        elif held is not None:
            held[1].close()  # another screen, window or pointer setting: a new share
        for attempt in (1, 2):
            share = wayland_screen.Share(key[0], key[1], token)
            # Asked once more after a refusal, the desktop may still be restarting its crashed share helper and
            # show no question at all: the note "your desktop is asking" (said for the words below) waited for
            # one that never came (0.6 test build 9), so the second try doesn't claim a question is open.
            self.status = ("starting the screen share" if token
                           else "waiting for your answer to the system's screen-share question" if attempt == 1
                           else "asking the desktop again for the screen share")
            try:
                try:
                    fd, node = share.open(stop)
                    break
                except wayland_screen.Cancelled as exc:
                    share.close()
                    if stop.is_set() or self._restart.is_set():
                        return ""
                    log.info("%s: screen share not started (%s)", self.id, exc)
                    # "refused" with nobody answering: GNOME's share helper crashed (quick bloom switches, Ubuntu
                    # test PC 0.6-3/0.6-4) and the portal starts a new one, so it's asked once more, kept pick and
                    # all: a crash dropped the kept answer and the question came back (0.6 test build 4).
                    again = (str(exc) == "refused" and attempt == 1
                             and not stop.wait(wayland_screen.REFUSED_AGAIN_SECONDS) and not self._restart.is_set())
                    if again:
                        log.info("%s: the desktop refused without an answer (its share helper may have restarted); "
                                 "asking once more", self.id)
                        continue
                    if stop.is_set() or self._restart.is_set():
                        return ""
                    if str(exc) == "canceled":  # the person closed the question, kept pick or not: wait for them
                        if token:  # the desktop asked although a pick was kept, so it no longer works
                            wayland_screen.keep_token(self.id, pick, "")
                        return wayland_screen.CANCELLED  # (it asked again at once: Ubuntu test PC, 0.6 test build 5)
                    if token:  # the kept pick no longer works (the window closed): ask again next time
                        wayland_screen.keep_token(self.id, pick, "")
                        return "the kept screen share didn't come back"
                    if str(exc) != "refused":
                        return wayland_screen.CANCELLED
                    return wayland_screen.REFUSED
                except Exception as exc:  # noqa: BLE001 (no portal, no session bus)
                    share.close()
                    return f"the screen-share portal can't be reached ({exc})"
            except BaseException:
                share.close()
                raise
        if share.new_token:
            wayland_screen.keep_token(self.id, pick, share.new_token)
            token = share.new_token
        return self._read_wayland(share, fd, node, key, token, stop)

    def _read_wayland(self, share, fd: int, node: int, key: tuple, token: str, stop: threading.Event) -> str:
        """Read the share's stream through SprigCastPipeWire until stopped or it ends. Hidden (sleep) with no
        kept answer, the portal session is held, not ended: it costs nothing while no stream is read (the helper
        goes), and showing the leaf again needs no new question."""
        grab = None
        try:
            try:
                grab = wayland_screen.start_helper(fd, node)
            except OSError as exc:
                return str(exc)
            finally:
                os.close(fd)  # the helper has its own copy
            fps = max(1, min(60, int(float(self.settings.get("fps_limit", 0) or 0) or self.canvas_fps or 30)))
            shown = False
            while not (stop.is_set() or self._restart.is_set()):
                picture = grab.take()
                if picture is not None:
                    if not shown:
                        shown = True
                        self.status = f"capturing {picture.shape[1]}x{picture.shape[0]} @ {fps}"
                    if self._due():
                        self._hand(picture, "shared by the desktop (Wayland)")
                        # Wayland's share is never shrunk here: the picture is the screen's own size. (`grow` from the
                        # Mac path was named here and ended the capture thread on its first frame, 2026-12-03 CI.)
                        self._size = (picture.shape[1], picture.shape[0])
                elif not grab.alive and grab.exit_code() is not None:
                    code = grab.exit_code()
                    return wayland_screen.EXITS.get(code, grab.error or f"the helper ended ({code})")
                stop.wait(0.004)
            return ""
        finally:
            if grab is not None:
                grab.close()
            if self._asleep and stop.is_set() and not token:
                self._held = (key, share)
            else:
                share.close()

    # A Mac (ScreenCaptureKit) ----------------------------------------------------------------------

    def _supervise_mac(self, stop: threading.Event) -> None:
        """A Mac: SprigCast's ScreenCaptureKit helper (sources/mac_screen.py) captures the screen or one window.
        Found again every RETRY_SECONDS when it isn't there (a window closed and opened again)."""
        from sprigcast.sources import mac_screen

        if not mac_screen.supported():
            self.status = "unavailable: this SprigCast has no screen helper"
            return
        told = None
        while not stop.is_set():
            self._restart.clear()
            target = self._target()
            if target is None:
                self.status = "waiting for target"
                self._restart.wait(RETRY_SECONDS)
                continue
            said = self._grab_mac(target, stop)
            if said and said != told:
                told = said
                log.info("%s: Mac screen capture stopped: %s", self.id, said)
            if not (stop.is_set() or self._restart.is_set()):
                self._closed()
                self.status = said if said == mac_screen.REFUSED else "waiting for target"
                self._restart.wait(RETRY_SECONDS if said == mac_screen.REFUSED else QUICK_RETRY_SECONDS * 4)

    def _grab_mac(self, target: dict[str, Any], stop: threading.Event) -> str:
        """Capture until stopped or the helper ends; returns why it ended ("" when stopped)."""
        from sprigcast.sources import mac_screen

        fps = max(1, min(60, int(float(self.settings.get("fps_limit", 0) or 0) or self.canvas_fps or 30)))
        own_most = int(self.settings.get("max_height", 0) or 0)
        max_height, grow = mac_shrunk(self._size, self.shrink, own_most)
        self._mac_grow = grow  # engine_layout: the engine draws the shrunk picture at the screen's own size
        if grow != 1.0:
            log.info("%s: the screen is shown at %g of its size: captured at %d pixels high, not %d",
                     self.id, self.shrink, max_height, self._size[1])
        try:
            grab = mac_screen.Capture(target, fps, bool(self.settings.get("cursor", True)), max_height=max_height)
        except OSError as exc:
            return str(exc)
        try:
            shown = False
            while not (stop.is_set() or self._restart.is_set()):
                feed = grab.feed  # the native engine: it takes the pictures from the helper's file itself
                if feed is not None:
                    if self._feed is not feed:
                        self._feed = feed  # engine_player: the render thread hands it to the engine
                    if feed.linked:
                        if not shown and grab.shown:
                            shown = True
                            w, h = grab.size
                            self.status = f"capturing {w}x{h} @ {fps}"
                            log.info("%s: the engine takes the Mac screen's pictures itself", self.id)
                        if grab.size[0]:
                            self._size = _own_size(grab.size, grow)
                        if not grab.alive and grab.exit_code() is not None:
                            code = grab.exit_code()
                            return mac_screen.EXITS.get(code, grab.error or f"the helper ended ({code})")
                        if self._should_retarget():
                            return ""
                        stop.wait(0.05)
                        continue
                picture = grab.take()
                if picture is not None:
                    if not shown:
                        shown = True
                        self.status = f"capturing {picture.shape[1]}x{picture.shape[0]} @ {fps}"
                    if self._due():
                        self._hand(picture, "from the Mac screen helper")
                        # The screen's own size, not the shrunk picture's: the leaf is laid out by it, and the next
                        # shrink is worked out from it. The shrunk size here made each shrink shrink again (768x480,
                        # 192x120, 48x30) and the leaf shrink with it (2018 MacBook Pro, 0.6 test build 3).
                        self._size = _own_size((picture.shape[1], picture.shape[0]), grow)
                elif not grab.alive and grab.exit_code() is not None:
                    code = grab.exit_code()
                    return mac_screen.EXITS.get(code, grab.error or f"the helper ended ({code})")
                if self._should_retarget():
                    return ""
                stop.wait(0.004)
            return ""
        finally:
            if grab.feed is not None and self._feed is grab.feed:
                self._feed = None  # the render thread lets the engine's copy go
            grab.close()


def _own_size(captured: tuple[int, int], grow: float) -> tuple[int, int]:
    """A Mac screen captured small (mac_shrunk's `grow`): the screen's own size."""
    if grow == 1.0:
        return captured
    return (round(captured[0] * grow), round(captured[1] * grow))


def mac_shrunk(size: tuple[int, int], shrink: float, own_most: int = 0) -> tuple[int, int]:
    """(the helper's --max-height, what a picture's size is multiplied by to get the screen's own size).

    A Mac screen shown at half its size or less is captured that small on the graphics card (the renderer says
    how small with set_shrink, as for a video). A Retina screen is 3360 x 2100: 28 MB a picture to copy, and waking
    it in a transition took 86 ms of a frame on a 2018 MacBook Pro (build 36, row 215). A height set by hand
    (max_height) that is smaller still wins, and the size then is the picture's own."""
    if shrink >= 1.0 or not size[1]:
        return own_most, 1.0
    small = max(2, round(size[1] * shrink))
    if own_most and own_most <= small:
        return own_most, 1.0
    return small, size[1] / small


def _x11_packets(container, stream):
    """x11grab's pictures as X11 draws them. Its own call, so the stall watch sees the wait for the next one as a
    wait (pacing._IDLE_CALLS), not a busy capture: "everything waited 1319 ms ... _grab_x11" was this (row 180)."""
    yield from container.demux(stream)


def bgrx_picture(frame) -> np.ndarray:
    """An x11grab frame (bgr0: blue, green, red, one unused byte) as height x width x 4, rows unpadded."""
    plane = frame.planes[0]
    rows = np.frombuffer(plane, dtype=np.uint8).reshape(frame.height, plane.line_size)
    return rows[:, : frame.width * 4].reshape(frame.height, frame.width, 4)


@register("display_capture")
class DisplayCaptureSource(_CaptureSource):
    """Settings: monitor (1-based index), cursor (bool)."""

    @property
    def channel_order(self) -> str:  # type: ignore[override]
        return "BGRX" if x11_enum.here() else "BGRA"  # X11's screen has no see-through

    @property
    def shrinks(self) -> bool:
        """Mac: captured as small as it's shown (mac_shrunk). Screens don't change size while captured, so the
        leaf's size is known from the full-size picture before it's ever shrunk."""
        return mac_screen.here()

    @property
    def engine_layout(self) -> tuple[int, int] | None:
        """A Mac screen captured smaller than it is (mac_shrunk) and handed to the engine as it comes: the size the
        engine draws its pictures at, the screen's own. Unset, the
        engine drew the shrunk picture at its own size: a quarter of the leaf (Maple, 0.6 test build 4)."""
        if getattr(self, "_mac_grow", 1.0) == 1.0 or not self._size[0] or not self._size[1]:
            return None
        return (int(self._size[0]), int(self._size[1]))

    def update(self, settings: dict[str, Any]) -> None:
        if settings != self.settings and self.shrink != 1.0:
            self.shrink = 1.0  # another screen maybe: its own size is learnt at full size first
        super().update(settings)

    def set_shrink(self, shrink: float) -> None:
        """Render thread: shown at most `shrink` of its size; the helper starts again at that size."""
        if shrink != self.shrink:
            self.shrink = shrink
            if mac_screen.here() and self._thread is not None:
                self._restart.set()

    def _target(self) -> dict[str, Any] | None:
        index = int(self.settings.get("monitor", 1))
        if wayland_screen.session():
            return {"wayland": wayland_screen.MONITOR}
        if x11_enum.here():
            from sprigcast.sources.win32_enum import list_monitors

            monitors = list_monitors()
            found = next((m for m in monitors if m.index == index), monitors[0] if monitors else None)
            return None if found is None else {"x11_box": (found.x, found.y, found.width, found.height)}
        if mac_screen.here():
            display = mac_screen.display_id(index)
            return None if display is None else {"mac_display": display}
        return {"monitor_index": index}


@register("window_capture")
class WindowCaptureSource(_CaptureSource):
    """Settings: title, process (exe name), cursor (bool), match ("app", the default, or "title").

    The window is looked up by its process and title every time capture (re)starts, so a game that is
    restarted, or a browser whose title changes, is found again.
    """

    @property
    def channel_order(self) -> str:  # type: ignore[override]
        return "BGRX" if x11_enum.here() else "BGRA"

    def _target(self) -> dict[str, Any] | None:
        from sprigcast.sources.win32_enum import find_window

        if wayland_screen.session():
            return {"wayland": wayland_screen.WINDOW}
        title, process = str(self.settings.get("title", "")), str(self.settings.get("process", ""))
        if not title and not process:  # a Window Capture just added from + Add: nothing picked yet
            return None
        own = {"include_own": True} if self.settings.get("sprigcast", False) else {}  # Show SprigCast: its windows too
        if self.settings.get("match") == "title":  # Find it again by: Exact title
            window = find_window(title, process, exact=True, **own)
        else:  # Same app (the default): a browser whose title changes is still found
            window = find_window(title, process, **own)
        if window is None:
            return None
        if x11_enum.here():
            return {"x11_window": window.hwnd}
        if mac_screen.here():
            return {"mac_window": window.hwnd}
        self._follow = None
        if self.settings.get("sprigcast", False) and self.settings.get("popups", True) and _is_own(window):
            display = _display_of(window.hwnd)
            if display:
                # SprigCast's own window: its menus and pop-ups are windows of their own, so a window capture
                # never sees them. The display is captured instead, cut to where the window is.
                self._follow = (window.hwnd, display)
                return {"window_hwnd": window.hwnd, "display_handle": display}
        return {"window_hwnd": window.hwnd}

    _display_checked = 0.0

    def _should_retarget(self) -> bool:
        follow = self._follow
        if follow is None:
            return False
        now = time.monotonic()
        if now - self._display_checked < 2.0:
            return False
        self._display_checked = now
        return _display_of(follow[0]) not in (0, follow[1])  # moved to another display: capture that one


@register("game_capture")
class GameCaptureSource(WindowCaptureSource):
    """A game. mode "any" (the default): the full-screen game in front; "window": one game's window (title and
    process, like a window capture); "hotkey": the window that was in front when you pressed its hotkey (saved
    as its title and process). The cursor is off by default, as games draw their own.

    In "any" mode it switches when another full-screen game comes to the front, and keeps the last game
    while you alt-tab to the desktop or a chat, so the stream doesn't flash your other windows.

    see_through (off by default) keeps the game's transparency; off, the picture is solid, as games mean it.
    fps_limit caps how many frames a second are copied (0 = every frame the game draws).
    """

    label = "Game capture"
    CHECK_SECONDS = 2.0

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._game: tuple[int, int, str] | None = None  # (window handle, pid, exe) of the game being shown
        self._checked = 0.0

    @property
    def channel_order(self) -> str:  # type: ignore[override]
        return "BGRA" if self.settings.get("see_through", False) else "BGRX"

    def _mode(self) -> str:
        return str(self.settings.get("mode", "any"))

    def _target(self) -> dict[str, Any] | None:
        if self._mode() in ("window", "hotkey"):
            if self._mode() == "hotkey" and not (self.settings.get("title") or self.settings.get("process")):
                return None  # the hotkey hasn't been pressed yet
            return super()._target()
        from sprigcast.sources.app_audio import fullscreen_window

        found = fullscreen_window()
        if found is not None:
            self._game = found
        if self._game is None or not _window_alive(self._game[0]):
            self._game = None
            return None
        self.status = f"capturing {self._game[2]}"
        return {"window_hwnd": self._game[0]}

    def _should_retarget(self) -> bool:
        if self._mode() != "any":
            return False
        now = time.monotonic()
        if now - self._checked < self.CHECK_SECONDS:
            return False
        self._checked = now
        from sprigcast.sources.app_audio import fullscreen_window

        found = fullscreen_window()
        return found is not None and self._game is not None and found[0] != self._game[0]


def _is_own(window) -> bool:
    import os

    return int(getattr(window, "pid", 0) or 0) == os.getpid()


def _display_of(hwnd: int) -> int:
    """The HMONITOR a window is on (most of it), or 0."""
    import ctypes

    try:
        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        return int(user32.MonitorFromWindow(ctypes.c_void_p(hwnd), 2) or 0)  # MONITOR_DEFAULTTONEAREST
    except (AttributeError, OSError):
        return 0


def window_box(hwnd: int, display: int, width: int, height: int) -> tuple[int, int, int, int] | None:
    """(left, top, right, bottom) of a window on its display's picture, cut to the picture; None while it's
    minimized or off it. The window's visible frame (DWM's), less the display's corner, in real pixels."""
    import ctypes
    from ctypes import wintypes

    try:
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        if not user32.IsWindow(hwnd) or user32.IsIconic(hwnd):
            return None
        r = wintypes.RECT()
        if dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:  # frame bounds
            user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                        ("dwFlags", wintypes.DWORD)]

        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(mi)
        if not user32.GetMonitorInfoW(ctypes.c_void_p(display), ctypes.byref(mi)):
            return None
    except (AttributeError, OSError):
        return None
    return box_on_display((r.left, r.top, r.right, r.bottom), (mi.rcMonitor.left, mi.rcMonitor.top), width, height)


def box_on_display(window: tuple[int, int, int, int], corner: tuple[int, int], width: int,
                   height: int) -> tuple[int, int, int, int] | None:
    """A window's rectangle moved to its display's picture and cut to it; None when under 2 pixels is left."""
    left, top = max(0, window[0] - corner[0]), max(0, window[1] - corner[1])
    right, bottom = min(width, window[2] - corner[0]), min(height, window[3] - corner[1])
    return (left, top, right, bottom) if right - left >= 2 and bottom - top >= 2 else None


def _package_target(target: dict[str, Any]) -> dict[str, Any]:
    """The windows-capture package's words for a target: a window with its pop-ups is its display there."""
    display = int(target.get("display_handle") or 0)
    if not display:
        return target
    import ctypes
    from ctypes import wintypes

    found: list[int] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                       wintypes.LPARAM)

    def each(monitor, _dc, _rect, _data):
        found.append(int(monitor or 0))
        return True

    ctypes.windll.user32.EnumDisplayMonitors(None, None, callback_type(each), 0)
    return {"monitor_index": found.index(display) + 1} if display in found else {"window_hwnd": target["window_hwnd"]}


def _monitor_handle(index: int) -> int:
    """The HMONITOR of display ``index`` (1-based, in Windows' order, as windows-capture counts them); 0 if none."""
    import ctypes
    from ctypes import wintypes

    found: list[int] = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                                       wintypes.LPARAM)

    def each(monitor, _dc, _rect, _data):
        found.append(int(monitor or 0))
        return True

    try:
        ctypes.windll.user32.EnumDisplayMonitors(None, None, callback_type(each), 0)
    except (AttributeError, OSError):
        return 0
    return found[index - 1] if 1 <= index <= len(found) else 0


def _window_alive(hwnd: int) -> bool:
    import ctypes

    return bool(ctypes.windll.user32.IsWindow(hwnd))
