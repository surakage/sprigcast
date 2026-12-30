"""The render thread: paces ticks, applies UI commands, draws every enabled canvas."""

from __future__ import annotations

import logging
import math
import os
import queue
import sys
import threading
import time
import weakref
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from types import SimpleNamespace
from typing import Any

import numpy as np

from sprigcast.audio import listen
from sprigcast.audio.mixer import Ducking
from sprigcast.audio.native_mixer import make_mixer, make_monitor
from sprigcast.audio.monitor import Monitor  # noqa: F401 (Python's mixer plays with it, via make_monitor)
from sprigcast.core.events import (
    AudioLevels,
    EngineError,
    ReplaceCollection,
    Shutdown,
    SourceInfo,
    Stats,
    SwitchBlooms,
    UpdateSourceSettings,
)
from sprigcast.core.filters import SOUND_LEVELS, AudioChain, video_effects, with_flips, with_item
from sprigcast.core import drawn, pacing, painted, retire, worn
from sprigcast.core.painted import Clear as _Clear
from sprigcast.core.mailbox import Mailbox
from sprigcast.core.scene import (
    PART_KIND,
    STATE_FADE_S,
    Filter,
    Scene,
    SceneCollection,
    SceneItem,
    drawing_fps,
    item_key,
)
from sprigcast.core.source import Source, create_source, source_class
from sprigcast.render import move, stand_by_frames
from sprigcast.render.stinger import StingerPlayer, open_stinger
from sprigcast.render.worn_feed import WornFeed

log = logging.getLogger(__name__)
EASED_KINDS = ("fade", "slide", "swipe", "wipe", "leaf", "bloom")  # transitions Easing applies to (and Move)
_LIVE = lambda: None  # the engine made last (stir)


def stir() -> None:
    """Something outside changed what the render thread must do (a recording paused or went on): its next tick
    works instead of resting. Any thread."""
    engine = _LIVE()
    if engine is not None:
        engine._stirred = True


SLEEP_AFTER = 5.0  # seconds a source with its eye off (in a bloom still on screen) stays ready, so a quick
# hide and show is instant. Off air, a source sleeps as soon as nothing draws it: when a cut lands, or when a
# transition out of its bloom ends (the user's rule, 2026-11-16: the transition is the handover).
# Cameras and capture cards take a second or two to open, so they wait longer before closing; closing
# them lets the camera's own app (Elgato Camera Hub: 11% CPU, 22% GPU on the user's PC) go idle too.
CAMERA_SLEEP_AFTER = 30.0
# A canvas nobody takes a picture of (no preview on screen, no recording, stream, virtual camera or projector: the
# window minimised while not live, or the vertical canvas while only the horizontal one goes out) isn't drawn by the
# native engine (canvas_taken); its sources rest too once it has stayed that way this long (next-level item 2,
# "sleep what nobody sees"). Long enough that a quick minimise and restore wakes nothing. Cameras keep their own
# wait (CAMERA_SLEEP_AFTER), and stay open while live. Off switch: SPRIGCAST_NO_SLEEP_UNTAKEN=1.
UNTAKEN_SLEEP_AFTER = 10.0
# A camera that's needed again soon after it closed waits longer next time: twice as long each time it comes
# back within CAMERA_BACK_SOON_S, up to CAMERA_SLEEP_MAX. On the PC (2026-11-16) one closed and opened 14 times
# an hour as blooms switched, each time starting Camera Hub again. Left closed that long, it's back to 30 s.
CAMERA_SLEEP_MAX = 300.0
CAMERA_BACK_SOON_S = 600.0
GRAPHICS_LOST_TICKS = 30  # frames failing this many ticks in a row: the graphics driver reset, start graphics again
GRAPHICS_RETRY_S = 2.0  # while a new start of the graphics fails, try again this often
# Starts of the graphics close together wait longer each time (2, 4, 8 ... up to 60 s): each one makes every
# source again. The native simple run (2026-11-18) restarted ~10 times a minute for 5 minutes on a picture that
# kept failing, and memory climbed ~1 GB a minute.
GRAPHICS_RESTART_CALM_S = 120.0  # a start this long after the last one counts as the first again
GRAPHICS_RESTART_MAX_S = 60.0
FIRST_UPLOAD_BYTES = 24 * 1024 * 1024  # first pictures after a wake copied to the card per tick, at most (+1)
WAKE_BUDGET_S = 0.004  # waking sources takes at most about this of one tick; the rest wake on the next ticks
WAKE_LOG_S = 0.003  # a source this slow on a frame that woke some is named in the "waking frame" log line
SLOW_STEP_S = 0.008  # a step of a frame this long: note where the window's thread is (the late-frame line says)
WINDOW_LOOK_S = 1.0  # ...at most this often (reading the stacks holds Python's lock)
LATE_LOG_EVERY_S = 10.0  # late-frame log lines at most this often (the rest are counted in the next one)
GPU_STALL_S = 0.3  # the card behind this long stopped the whole app (the window too): log who was using it
GPU_SKIP_MAX_S = 2.0  # the card stuck longer than this (a lost device?): draw anyway, waiting as before
SOURCE_BUDGET_MS = 5.0  # a source averaging more than this per frame is drawn less often (see _charge)
BUDGET_LOG_S = 300.0  # after a source's slow-down and recovery lines, its next ones wait this long (_charge)

CHARGE_CAP_MS = 4 * SOURCE_BUDGET_MS  # the most one frame adds to a source's average (_charge)
OWN_PACE_KINDS = frozenset({"camera"})  # pictures at their own rate: never drawn less often
BUDGET_MARGIN = 0.8  # ...and drawn more often again only under this share of the lower step's budget
BUDGET_BACK_S = 10.0  # slowed again this soon after going back to its full pace...
BUDGET_HOLD_S = 60.0  # ...it keeps the slower one this long (_charge)
WAKE_WAIT_S = 2.0  # a switch to a bloom whose camera is closed shows the old bloom until it opens, at most this
STAGED_VIEW = "~next:"  # + canvas id: the engine's view of the bloom Build edits there (Engine._native_views)
PYTHON_SAID_EVERY_S = 10.0  # how often the log may say who draws the picture
PART_VIEW = "~part"  # the engine's view of the sprig open in Build
SHOT_KINDS = frozenset({"bloom", "grab", "clean"})  # set_view(shot=True): views the engine draws for one picture
NATIVE_PICTURE_WAIT_S = 0.5  # how long a picture waits for the engine to take its view before Python draws it
CLEAN_VIEW = "~clean:"  # + canvas id: the engine's view of the bloom on air without Source record's left-out sources
LATE_CARRIED = "late tick, no frame lost: the engine drew and handed on every frame itself"
LATE_CARRIED_SAY_S = 0.25  # a carried late tick is said (not just in the debug log) when Python woke this late
WAITED_S = 0.05  # a frame this long in which the render thread ran under half the time: it waited (_waited)
PREVIEW_FPS = 30  # the UI draws previews about 30 times a second; copying more is wasted
EXACT_PREVIEWS = sys.platform != "win32"  # previews copied at exactly their on-screen size (Engine._preview_size)
# Resting ticks (Engine._rests): while the native engine draws and hands on every frame by itself and nothing of
# Python's changes, the render thread's tick has nothing to do each frame. It then works only as often as a
# preview is due (or this often with none shown), and at once when anything is asked of it.
REST_CALM_S = 0.5  # nothing of Python's needed a frame for this long before ticks rest
WHOLE_TICKS = os.environ.get("SPRIGCAST_WHOLE_TICKS", "0") not in ("", "0")  # see Engine._light_tick
REST_MAX_S = 0.07  # the longest stretch between two working ticks
FAIL_RETRY_S = 1.0  # a source whose picture keeps failing is asked again about once a second, not every frame
CLOSE_ALL_S = 4.0  # quitting: sources close side by side for at most this long


def engine_rate(pace: tuple | None, before: tuple | None) -> tuple[float, float, int] | None:
    """(frames a second, ms a frame, frame times missed) of the native engine between two of its health checks
    (Engine._engine_pace), or None when there aren't two different ones to tell from."""
    if pace is None or before is None or pace[0] <= before[0] or pace[1] < before[1]:
        return None
    return (pace[1] - before[1]) / (pace[0] - before[0]), float(pace[3]), max(0, int(pace[2] - before[2]))


# An item of a view drawn with looks of its own (Engine.set_view_effects): its effects list only has to be non-empty
# for the engines to look the item up under its item key.
VIEW_LOOK = Filter(id="view-look", kind="view_look", name="View look", enabled=False)


_bad_size_told: set[str] = set()


def size_of(source) -> tuple[int, int]:
    """A source's size, whatever its settings hold. A color source whose width had been set to "" raised here on
    every frame, and once outside the per-frame guard, which ended the drawing thread for good (sim PC, test
    build 16, 2026-11-28). A source that can't say its size counts as 1 x 1 and is logged once."""
    try:
        width, height = source.size
        return int(width), int(height)
    except Exception as exc:  # noqa: BLE001 (any source, any plugin)
        sid = str(getattr(source, "id", "") or getattr(source, "source_id", "") or id(source))
        if sid not in _bad_size_told:
            _bad_size_told.add(sid)
            log.warning("source %s (%s) can't say its size (%s: %s): drawn as 1 x 1 until its settings are mended",
                        sid, getattr(source, "kind", "?"), type(exc).__name__, exc)
        return 1, 1


class Frame:
    """One finished canvas image, top row first: RGBA bytes, or NV12 (Y plane then CbCr) at an output's size."""

    __slots__ = ("canvas_id", "width", "height", "data", "time", "fmt", "canvas_size")

    def __init__(self, canvas_id: str, width: int, height: int, data: bytes, time: float = 0.0, fmt: str = "rgba",
                 canvas_size: tuple[int, int] | None = None):
        self.canvas_id, self.width, self.height, self.data = canvas_id, width, height, data
        self.time = time  # perf_counter() at the start of the tick that drew it
        self.fmt = fmt
        self.canvas_size = canvas_size or (width, height)  # the canvas it shows (a preview may be smaller)


def _engine_writer(callback) -> bool:
    """Whether a frame tap's owner (a Recorder) goes through the engine's own writer (Recorder.uses_writer), so
    the native engine can hand it its frames itself (link_writer): asked whatever the writer is doing right now,
    so its output stays the same for the whole recording."""
    owner = getattr(callback, "__self__", None)
    uses = getattr(owner, "uses_writer", None)
    if owner is None or uses is None or not callable(getattr(owner, "link_writer", None)):
        return False
    try:
        return bool(uses())
    except Exception:  # noqa: BLE001 (never let a question break the tick)
        return False


def _engine_outputs(native) -> int:
    from sprigcast import sprigcore

    return int(getattr(native, "max_outputs", sprigcore.ENGINE_OUTPUTS))


def _wants_gpu(callback) -> bool:
    """Whether a frame tap's owner (a Recorder) takes frames on the card right now (wants_gpu_frames)."""
    wants = getattr(getattr(callback, "__self__", None), "wants_gpu_frames", None)
    if wants is None:
        return False
    try:
        return bool(wants())
    except Exception:  # noqa: BLE001 (never let a question break the tick)
        return False


WARM_STINGERS = 4  # stinger clips kept open ahead of a switch, at most
STINGER_WAIT_S = 2.0  # a stinger clip that has not started by then is swapped for a quick fade


def file_stamp(path: str) -> tuple | None:
    """(size, change time) of a file, or None: a stinger opened ahead is opened again if its file was replaced since
    (user 2026-12-30: their overlay's theme switch copies that theme's stinger over the one SprigCast plays)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_size, st.st_mtime_ns


def stinger_path(transition, canvas) -> str:
    """The clip a canvas plays: the vertical one on a tall canvas when there is one."""
    sting = transition.stinger
    if canvas.height > canvas.width and sting.vertical_path:
        return sting.vertical_path
    return sting.path


@dataclass
class Running:
    """A transition in progress on one canvas."""

    outgoing: object  # the Scene it changes from
    began: float | None  # perf_counter time; None while a stinger clip is still opening
    duration: float  # seconds
    settings: object  # the Transition
    stinger: StingerPlayer | None = None
    wipe_map: str = ""  # wipe image path
    queued: float = field(default_factory=time.perf_counter)



def _since(missed: int) -> str:
    """How many more times a quieted log line's state changed since it was last said."""
    return f" (changed {missed} more times since its last line)" if missed else ""

class Engine:
    def __init__(self, collection: SceneCollection):
        self.commands: queue.Queue = queue.Queue()  # UI -> engine
        self.events: queue.Queue = queue.Queue()  # engine -> UI
        self.frames: dict[str, Mailbox[Frame]] = {c.id: Mailbox() for c in collection.canvases}
        self.part_frames: Mailbox[Frame] = Mailbox()  # the part open in the Part editor, if any
        self.editing_part: str | None = None  # set by the UI: which part to read back for the Part editor
        # This tick's sprig textures and which sprigs were drawn (screenshots redraw the ones holding Snap).
        self._part_textures: dict = {}
        self._parts_used: set[str] = set()
        self._collection = collection.model_copy(deep=True)
        self._plan = None  # see _sprig_plan
        self._sources: dict[str, Source] = {}
        self._stopped_unknown: set[str] = set()  # sources whose plugin was removed while they ran
        self._thread = threading.Thread(target=self._run, name="sprigcast-render", daemon=True)
        self._stopping: threading.Thread | None = None  # see stop(wait=False)
        self.mixer = make_mixer(lambda levels: self.events.put(AudioLevels(levels)))  # the engine's, or Python's
        self.monitor = make_monitor(self.mixer)  # plays monitored sources on the speakers, opened only when one is
        self._monitoring = False
        self._taps: dict[str, list[Callable[[Frame], None]]] = {}  # canvas id -> recorders, later streams
        self._taps_lock = threading.Lock()
        self.pictured: tuple[str, ...] = ()  # canvases a screenshot is being taken of (app/screenshot.py grab)
        self._grabs: list[tuple] = []  # (source id, callback, raw, limit, filters): see grab_source
        self._transitions: dict[str, Running] = {}  # canvas id -> the transition it is in
        self._warm: dict[tuple, object] = {}  # (path, limit, gain) -> a stinger player opened ahead (_warm_stingers)
        self._ending = False  # the render loop is ending: nothing more is opened ahead
        self._warm_lock = threading.Lock()
        self._warming: dict[tuple, threading.Thread] = {}  # stingers being opened ahead, on a thread of their own
        self._warm_wanted: list[tuple] = []
        self._filtered: frozenset[str] = frozenset()  # sources with video filters, see _sync_filters
        # canvas id -> (outgoing scene, give up at, sources still opening): a switch waiting for them
        self._waking: dict[str, tuple] = {}
        # Sources that had a picture when they went to sleep (their texture let go): a switch back to their bloom
        # waits for their first picture, as for a camera, so the first uploads can be spread over a few ticks.
        self._had_picture: set[str] = set()
        self._sprigs_held: frozenset = frozenset()  # canvases whose new bloom's sprigs weren't drawn this tick
        self._woke = 0  # sources woken this tick (the waking-frame log line)
        self._tick_now = 0.0
        self._worn = WornFeed()  # what plugins draw on a camera's own picture (core/worn.py)
        self._face_feed = None  # render/native_faces.py FaceFeed, made on the native engine's first frame
        self._tap_last: dict[int, float] = {}  # id(tap callback) -> when it last took a frame (_tap_due)
        self._clean_scenes: dict[str, tuple] = {}  # canvas id -> (bloom on air, left out, the bloom without them)
        self._stirred = True  # something was asked of the render thread since its last working tick: no rest
        self._busy_at = float("-inf")  # the last tick that did something only Python does
        self._painting: dict[str, float] = {}  # source id -> when it last made a picture (_light_tick)
        self.light_ticks = 0  # ticks that only asked the sources that are painting
        self._lazy_due = weakref.WeakKeyDictionary()  # a tap with every_s -> when its next picture is due
        self._worked_at = float("-inf")  # the last working tick
        self._next_preview = float("inf")  # when the next preview copy is due
        self._interval = 1.0 / 60  # seconds a tick (set by the loop)
        self.rested_ticks = 0  # ticks that had nothing to do and did nothing
        self._handed = False  # this tick took an output's frames from the native engine through Python
        self._rest_said = False
        global _LIVE
        _LIVE = weakref.ref(self)
        self._source_ms: dict[str, float] = {}  # source id -> average ms per frame it was asked for
        self._source_every: dict[str, int] = {}  # source id -> asked every Nth tick (over its budget)
        self._budget_logged: set[str] = set()
        self._wipe_maps: dict[str, np.ndarray] = {}  # wipe image path -> its small grey picture
        self._release_later: list[tuple[str, str]] = []  # ("canvas" | "texture", key) to free on the next tick
        self._pruned_at = 0.0  # when idle output targets were last let go (compositor.prune)
        self._state_fades: dict[str, tuple] = {}
        # Leaves showing or hiding with their own Show/Hide Transition: (main sprig id, source id) ->
        # (started, showing, LeafTransition). Drawn through _state_view, like a state fade.
        self._leaf_moves: dict[tuple[str, str], tuple] = {}
        self._held_clears: dict[str, tuple] = {}  # source id -> (its empty frame, when to hand it over)
        # Build: canvas id -> the bloom being edited there when it isn't on air. Rendered to "next:<canvas>"
        # for the preview only. The UI replaces the whole dict, so the render thread sees a consistent one.
        self.staged: dict[str, str] = {}
        self.peek: frozenset[str] = frozenset()  # blooms pointed at in Live: their sources wake ahead, nothing drawn
        # Which previews the UI is showing ("horizontal", "next:horizontal", "part"); None = all of them.
        # A canvas nobody watches and nothing records is not drawn or copied back at all; a watched one
        # is copied back at most PREVIEW_FPS times a second. The UI replaces the whole set.
        self.previews: frozenset[str] | None = None
        # How big each preview is on screen, in physical pixels: previews are shrunk on the GPU to that,
        # so a 1080p canvas shown at 600x340 copies 0.8 MB per frame instead of 8 MB.
        self.preview_sizes: dict[str, tuple[int, int]] = {}
        self._preview_at: dict[str, float] = {}
        self.preview_fps = PREVIEW_FPS  # 15 with Preview while live: Light (Settings → Video → This PC)
        self.readbacks = 0  # canvases copied from the GPU, for Stats
        self.late_ticks = 0  # frames not drawn in time so far (as in Stats.dropped_ticks)
        self.wait_free = True  # copy outputs and small previews back a tick late instead of waiting on the GPU
        # Sources nothing on screen shows rest: "not_cameras" (cameras stay ready, they take a second
        # to open), "all", or "off". Set by the UI from Settings → General.
        self.sleep_policy = "not_cameras"
        self.live = False  # streaming: cameras stay open off screen (set by the window, app/main_window.py)
        self._last_shown: dict[str, float] = {}  # source id -> when something on screen last showed it
        self._camera_wait: dict[str, float] = {}  # camera id -> how long it stays open off screen (see above)
        self._slept_at: dict[str, float] = {}  # camera id -> when it last closed
        self._told_hidden: dict[str, bool] = {}  # source id -> what set_hidden() last said (see _show_hidden)
        self._visible_fresh = False
        self._visible: set[str] = set()  # sources showing in what's drawn, this tick (see _show_hidden)
        self._untaken_said: frozenset[str] = frozenset()  # canvases last logged as nobody's (_untaken_canvases)
        # Source record: canvas id -> sources left out of its clean copy ("clean:<canvas id>"), which
        # frame taps on that id get. Replaced whole by the UI (see set_clean).
        self.clean_hidden: dict[str, frozenset[str]] = {}
        # Extra pictures for taps on "view:<name>" (the virtual camera): name -> (canvas id, kind, ref),
        # kind "bloom" (a bloom drawn whether or not it's on air), "source" (one source, fitted), "own" (one source
        # at its own size and the canvas's rate: Source record's file per source, add_source_tap) or
        # "scene" (ref is a Scene a plugin made, e.g. Instant replay's game with the camera in a corner).
        # Replaced whole by the UI (see set_view); drawn only while something taps them.
        self.views: dict[str, tuple[str, str, Any]] = {}
        self.previewing: str | None = None  # the plugin leaf whose preview is playing in Build (hear)
        self._view_at: dict[str, float] = {}  # view name -> when a screen-only view was last drawn
        # With the native engine: views it draws in a canvas slot of their own (name -> (canvas, scene)), views
        # of a bloom on air that ride on that canvas's outputs (canvas id -> names), and the views it served
        # this tick (Python's compositor leaves those alone).
        self._engine_views: dict = {}
        self._shot_views: frozenset[str] = frozenset()  # views only a screenshot reads (set_view shot=True)
        self._riders: dict[str, list[str]] = {}
        # The Filters window's own looks for its views (set_view_effects): item key -> VideoEffects, over the
        # filters' table, so its Before and After show its unapplied filters without touching the source's.
        self.view_effects: dict = {}
        self._window_looks: dict = {}  # the Filters window's, and one picture's own (_set_picture_look): both together
        self._picture_looks: dict = {}  # are view_effects
        self._looks_lock = threading.Lock()
        self._view_fx_seen: dict = self.view_effects
        self._base_effects: dict = {}
        self._view_scenes: dict = {}  # view name -> (what it was made from, (canvas, scene)): one scene a view
        self._served_views: set[str] = set()
        self._ticks = 0  # ticks drawn (each counts itself up early on): what a hold or a screenshot waits for
        # Freezes. Snap's (see hold): source id -> (token, first tick, until perf_counter), replaced whole under
        # _holds_lock. Freeze filters (the Freeze plugin): source id -> ("filter", run) and its time.time() end
        # (0: none), from _sync_filters. Each tick: _frozen (source id -> which freeze, for the ones frozen now)
        # and _caught (source id -> the freeze whose picture its texture holds: uploads stop once caught).
        self._holds: dict[str, tuple[object, float, float]] = {}
        self._holds_lock = threading.Lock()
        self._freeze_filters: dict[str, tuple[tuple, float]] = {}
        # Items frozen on their own (a Freeze among an item's effects): item key -> (("filter", run), its
        # time.time() end, 0: none), from _sync_filters, and the ones frozen this tick (item key -> which freeze).
        self._item_freezes: dict[str, tuple[tuple, float]] = {}
        self._item_frozen: dict[str, object] = {}
        self._frozen: dict[str, object] = {}
        self._caught: dict[str, object] = {}
        self._missed: dict[str, np.ndarray] = {}  # a frozen source's newest picture, shown when it's let go
        # One source failing (a plugin's, a driver's) is that source's problem only: the rest of the canvas and
        # the sound carry on. source id -> when to ask it for a picture again, and the last problem said.
        self._failing: dict[str, float] = {}
        self._failed_said: dict[str, tuple[str, str]] = {}
        self._boxes: dict[str, tuple] = {}  # a box_follows source -> the box it last had (Alerts: each alert's own)
        self._box_changed = False  # one changed: said at once, not with the next second's report
        # SPRIGCAST_ENGINE=native: the native engine draws the canvases for the previews (render/native_bridge.py).
        self._native = None
        self._drawing_rate = 0
        self._again = None  # render/native_again.py Again: the engine stopped and is being started again
        self._engine_starts: list[float] = []  # when that was, within its WINDOW_S
        self._drawing_on = None  # this tick's compositor (it may hold pictures the next engine needs)
        self._engine_edits = False  # this tick the native engine draws the sprig open in Build (PART_VIEW)
        self._build_asked: dict[str, str | None] | None = None  # Build's views asked for this tick (_native_views)
        self._python_drew = True  # last tick Python's compositor drew something (always, without the native engine)
        # Since when (perf_counter) and for what Python has drawn next to the native engine: Stream doctor says so
        # when it lasts (the filter lag of 2026-11-30 only showed in the log)
        self._slow_since: float | None = None
        self._slow_why: str | None = None
        self._refresh_outputs = False  # refresh_outputs() asked: outputs are made again next tick
        self._refresh_waiting = False  # ...and is waiting for the native engine's stuck frame
        self._stand_by = stand_by_frames.Cards()  # leaves showing the Stand By card instead of their picture
        self._held_back: dict = {}  # source id -> (frame, channel order, layout): pictures Python's compositor skipped

    # Called from the UI thread ----------------------------------------------

    def start(self) -> None:
        self.mixer.start()
        self._thread.start()

    def send(self, command) -> None:
        self.commands.put(command)

    def add_frame_tap(self, canvas_id: str, callback: Callable[[Frame], None],
                      nv12_size: tuple[int, int] | None = None) -> None:
        """Hand every finished frame of a canvas to callback, on the render thread. It must not block.

        With nv12_size the frame arrives already scaled and converted to NV12 on the GPU (what encoders
        want); outputs sharing a size share one conversion. Without it, the frame is RGBA at canvas size.
        """
        with self._taps_lock:
            self._taps.setdefault(canvas_id, []).append((callback, nv12_size))
        self._stirred = True

    def grab_source(self, source_id: str | None, callback: Callable[[np.ndarray | None], None],
                    raw: bool = False, limit: int = 1920, filters: list | None = None, room: float = 1.0) -> None:
        """Hand the next picture of one source (with its filters, or without them when raw), or of what's on
        air when source_id is None, to callback as an H x W x 4 RGBA array (None if there's nothing to
        picture), its longest side at most `limit`. With `filters` (copies, not the garden's own) it is drawn with
        those instead of its own: the Filters window's unapplied changes. room under 1 draws it that much smaller
        in the middle of the same picture (a leaned picture needs room around it). The callback runs on the
        render thread and must not block."""
        if self._native_grab(source_id, callback, raw, limit, filters, room):
            return
        with self._taps_lock:
            self._grabs.append((source_id, callback, raw, limit, filters, room))
        self._stirred = True

    def _native_grab(self, source_id, callback, raw: bool, limit: int, filters, room: float) -> bool:
        """grab_source from the native engine, when it draws: what's on air read from its canvas, or one source in
        a view of its own (native_picture), on a thread of its own so nothing waits. Python's compositor drew
        these (Snap's and the plugins' pictures, single-source screenshots), which woke it to draw the whole tick
        next to the engine. raw or `filters`: with those looks instead of its own (_picture_looks). A placed sprig
        is pictured while it is on air. False: Python draws it as before (a sprig that isn't on air, a picture the
        engine can't take; SPRIGCAST_NO_NATIVE_SHOTS=1)."""
        native = self._native
        if native is None or native.failed or os.environ.get("SPRIGCAST_NO_NATIVE_SHOTS"):
            return False
        collection = self._collection
        canvases = [c for c in collection.canvases if c.enabled] or collection.canvases
        if not canvases:
            return False
        canvas_id = canvases[0].id
        if source_id is not None:
            source = next((src for src in collection.sources if src.id == source_id), None)
            if source is None:
                return False
            if collection.part_of(source) is not None:  # a placed sprig: as the canvas that shows it lays it out
                canvas_id = next((c.id for c in canvases if source_id in self._on_air_sources(collection, c.id)), None)
                if canvas_id is None:
                    return False
        look = None
        if raw or filters is not None:
            look = video_effects(() if raw else filters)
        self._grab_count = getattr(self, "_grab_count", 0) + 1
        name = f"~grab-{self._grab_count}"

        def work() -> None:
            if source_id is None:
                got = self.native_shot(canvases[0].id)
            else:
                got = self.native_picture(name, canvas_id, "grab", (source_id, int(limit), float(room), look))
            if got is None:  # the engine couldn't: Python's compositor draws it on its next tick
                with self._taps_lock:
                    self._grabs.append((source_id, callback, raw, limit, filters, room))
                self._stirred = True
                return
            data, w, h = got
            picture = np.frombuffer(data, dtype=np.uint8).reshape(h, w, 4)[:, :, [2, 1, 0, 3]].copy()  # BGRA -> RGBA
            try:
                callback(picture)
            except Exception:
                log.exception("grab callback for %s failed", source_id or "the stream")

        threading.Thread(target=work, name="engine picture", daemon=True).start()
        return True

    def _serve_grabs(self, compositor, sizes) -> None:
        with self._taps_lock:
            grabs, self._grabs = self._grabs, []
        canvases = [c for c in self._collection.canvases if c.enabled] or self._collection.canvases
        for source_id, callback, raw, limit, filters, room in grabs:
            picture = None
            try:
                if source_id is None:
                    canvas = canvases[0] if canvases else None
                    if canvas is not None and canvas.id in compositor.targets:
                        data = compositor.read(canvas.id)
                        picture = np.frombuffer(data, dtype=np.uint8).reshape(canvas.height, canvas.width, 4).copy()
                else:
                    canvas_id = next((c.id for c in canvases if (source_id, c.id) in compositor.parts),
                                     canvases[0].id if canvases else "")
                    fx = None
                    if filters is not None and not raw:
                        from sprigcast.core.filters import video_effects

                        fx = video_effects(filters)
                    picture = compositor.render_source(source_id, sizes, canvas_id, limit, raw=raw, fx=fx, room=room)
            except Exception:
                log.exception("grabbing %s failed", source_id or "the stream")
            try:
                callback(picture)
            except Exception:
                log.exception("grab callback for %s failed", source_id or "the stream")

    def hold(self, source_ids, seconds: float, token: object | None = None) -> object:
        """Freeze these sources and sprig placements on the next frame drawn, for seconds (Snap: the screen holds
        still while the polaroid prints). Returns a token for let_go. With the token of a hold already on,
        only its time changes: it keeps the picture it caught. A frame drawn by a tick that started after this
        call already shows the frozen picture (screenshots wait for one, so they match it exactly)."""
        now = time.perf_counter()
        first = self._ticks + 1  # not the tick being drawn now (its sources are uploaded already): the next
        token = object() if token is None else token
        with self._holds_lock:
            holds = {k: v for k, v in self._holds.items() if v[2] > now}  # ended ones go
            for source_id in source_ids:
                old = holds.get(source_id)
                start = old[1] if old is not None and old[0] is token else first
                holds[source_id] = (token, start, now + max(0.0, float(seconds)))
            self._holds = holds
        self._stirred = True
        return token

    def let_go(self, token: object) -> None:
        """End a hold (the sources move again from the next frame)."""
        with self._holds_lock:
            self._holds = {k: v for k, v in self._holds.items() if v[0] is not token}
        self._stirred = True

    def add_source_tap(self, source_id: str, callback: Callable[[Frame], None],
                       nv12_size: tuple[int, int] | None = None, canvas_id: str | None = None) -> str:
        """Hand one source's own pictures to callback: the source alone at its own size, its looks on it, at the
        rate of canvas_id (the first enabled canvas when None), on the render thread like add_frame_tap. With
        nv12_size they come scaled and made NV12 on the graphics card. Returns the tap's name for
        remove_source_tap. Nothing is drawn for it while no tap is set; the native engine draws it in a canvas
        slot of its own, like the virtual camera's view (the engine has SC_ENGINE_CANVASES slots in all)."""
        collection = self._collection
        if canvas_id is None:
            canvas_id = next((c.id for c in collection.canvases if c.enabled), None) or \
                (collection.canvases[0].id if collection.canvases else "horizontal")
        name = f"~own:{source_id}:{id(callback)}"
        self.set_view(name, canvas_id, "own", source_id)
        self.add_frame_tap(f"view:{name}", callback, nv12_size)
        return name

    def remove_source_tap(self, name: str, callback: Callable[[Frame], None]) -> None:
        """Stop a tap add_source_tap made (name is what it returned)."""
        self.remove_frame_tap(f"view:{name}", callback)
        self.set_view(name, None)

    def source_size(self, source_id: str) -> tuple[int, int] | None:
        """A source's own picture size now (what add_source_tap hands over before any nv12_size), or None."""
        sizes = getattr(self, "_last_sizes", None) or {}
        got = sizes.get(source_id)
        return (int(got[0]), int(got[1])) if got else None

    def remove_frame_tap(self, canvas_id: str, callback: Callable[[Frame], None]) -> None:
        with self._taps_lock:
            taps = self._taps.get(canvas_id, [])
            taps[:] = [t for t in taps if t[0] != callback]
        self._stirred = True

    def refresh_outputs(self) -> None:
        """An output gets no frames (Recorder.check_flow): next tick the native engine's outputs and Python's
        output copies are let go and made again. Any thread."""
        self._refresh_outputs = True
        self._stirred = True

    def set_clean(self, canvas_id: str, hidden) -> None:
        """Source record: draw a copy of this canvas without these sources (None: stop drawing it)."""
        clean = dict(self.clean_hidden)
        if hidden is None:
            clean.pop(canvas_id, None)
        else:
            clean[canvas_id] = frozenset(hidden)
        self.clean_hidden = clean
        self._stirred = True

    def set_view(self, name: str, canvas_id: str | None = None, kind: str = "bloom", ref=None,
                 shot: bool = False) -> None:
        """Draw a bloom, a single source or a plugin's own Scene on a canvas's size for taps on "view:<name>"
        (None: stop). shot: a bloom pictured once (a screenshot off air): the native engine draws it in a slot of
        its own and native_shot("view:<name>") reads it there, with nothing tapping it. Python's compositor drew
        such a view before, every sprig of the bloom for the first time in one tick: a late frame of 35 to 57 ms
        for each screenshot (PC 2026-11-21)."""
        views = dict(self.views)
        if canvas_id is None:
            views.pop(name, None)
            self._shot_views = self._shot_views - {name}
        else:
            views[name] = (canvas_id, kind, ref)
            self._shot_views = (self._shot_views | {name}) if shot and kind in SHOT_KINDS else self._shot_views - {name}
        self.views = views
        self._stirred = True

    def set_view_effects(self, effects: dict) -> None:
        """Looks for items of views only (core/scene.py item_key of "view:<name>" and the source -> VideoEffects),
        replaced whole: the Filters window draws its Before and After with them. Any thread."""
        with self._looks_lock:
            self._window_looks = dict(effects)
            self.view_effects = {**self._window_looks, **self._picture_looks}
        self._stirred = True

    def _set_picture_look(self, key: str, look) -> None:
        """The look one picture is drawn with (native_picture, "grab"), next to the Filters window's (None: done)."""
        with self._looks_lock:
            looks = {k: v for k, v in self._picture_looks.items() if k != key}
            if look is not None:
                looks[key] = look
            self._picture_looks = looks
            self.view_effects = {**self._window_looks, **looks}

    def native_view_ready(self, name: str) -> bool | None:
        """Whether the native engine draws this shot view now (native_shot can read it). None: it never will (no
        native engine, or the view isn't one it takes), so a screenshot needn't wait for it."""
        from sprigcast.render.native_bridge import view_key

        native = self._native
        if native is None or native.failed or name not in self._shot_views:
            return None
        return name in self._engine_views and native.draws(view_key(name))

    def _view_scene(self, name: str, sizes: dict | None = None):
        """The scene a view draws, or None when what it names is gone."""
        from sprigcast.core.scene import Scene, SceneItem

        entry = self.views.get(name)  # set_view (any thread) may have just dropped it: PC run 2026-11-18 had
        if entry is None:  # a KeyError here fail a slideshow's start while Instant replay let go of its view
            return None, None
        canvas_id, kind, ref = entry
        collection = self._collection
        canvas = next((c for c in collection.canvases if c.id == canvas_id), None)
        if canvas is None:
            return None, None
        if kind == "bloom":
            return canvas, next((sc for sc in collection.scenes if sc.id == ref), None)
        if kind == "scene":
            return canvas, ref if isinstance(ref, Scene) else None
        if kind == "clean":  # the bloom on air without these sources (a screenshot while Snap's polaroid is up)
            scene = collection.active_scene(canvas_id) if canvas.enabled else None
            return canvas, self._clean_scene(f"shot:{canvas_id}", scene, ref) if scene is not None else None
        if kind == "grab":  # one source on its own at its own size, its longest side at most `limit` (grab_source)
            source_id, limit, room, look = ref  # room and look: see grab_source
            source = next((src for src in collection.sources if src.id == source_id), None)
            part = collection.part_of(source) if source is not None else None
            if part is not None:  # a placed sprig: its layout's own canvas
                laid_on = collection.shape_for(part, canvas_id).canvas
                w, h = next(((c.width, c.height) for c in collection.canvases if c.id == laid_on), (0, 0))
            else:
                w, h = (sizes or {}).get(source_id) or (0, 0)
            if not w or not h or source is None:
                return canvas, None
            made_from = (kind, canvas.id, source_id, limit, w, h, room, id(look))
            cached = self._view_scenes.get(name)
            if cached is not None and cached[0] == made_from:
                return cached[1]
            k = min(1.0, limit / max(w, h))
            size = (max(1, round(w * k)), max(1, round(h * k)))
            item = SceneItem(source=source_id, scale=k * room, x=size[0] * (1 - room) / 2, y=size[1] * (1 - room) / 2,
                             effects=[VIEW_LOOK] if look is not None else [])
            made = (canvas.model_copy(update={"width": size[0], "height": size[1]}),
                    Scene(id=f"view:{name}", name=name, canvas=canvas_id, items=[item]))
            self._view_scenes = {**self._view_scenes, name: (made_from, made)}
            return made
        if kind == "own":  # one source at its own size, its looks on it, nothing else: Source record's own files
            w, h = (sizes or {}).get(ref) or (0, 0)
            if not any(src.id == ref for src in collection.sources):
                return canvas, None
            cached = self._view_scenes.get(name)
            if not w or not h:
                # Asked without sizes (what stays awake), or the source isn't made yet: the last one made, else
                # one at the canvas's size until its own is known (the scene is what wakes the source).
                if cached is not None and cached[0][:3] == (kind, canvas.id, ref):
                    return cached[1]
                w, h = canvas.width, canvas.height
            made_from = (kind, canvas.id, ref, w, h)
            if cached is not None and cached[0] == made_from:
                return cached[1]
            size = (max(2, (int(w) + 1) // 2 * 2), max(2, (int(h) + 1) // 2 * 2))  # NV12 wants even sides
            made = (canvas.model_copy(update={"width": size[0], "height": size[1]}),
                    Scene(id=f"view:{name}", name=name, canvas=canvas_id, items=[SceneItem(source=ref)]))
            self._view_scenes = {**self._view_scenes, name: (made_from, made)}
            return made
        if kind in ("source", "draft"):
            # "draft": (source id, longest side) drawn small with its own looks (set_view_effects): the Filters
            # window. The same scene object while nothing changes, so the native engine isn't handed a new
            # snapshot every frame for it.
            source_id, long_side, room = (*ref, 1.0)[:3] if kind == "draft" else (ref, 0, 1.0)
            if not any(src.id == source_id for src in collection.sources):
                return canvas, None
            w, h = (sizes or {}).get(source_id) or (canvas.width, canvas.height)
            made_from = (kind, canvas.id, canvas.width, canvas.height, source_id, long_side, w, h, room)
            cached = self._view_scenes.get(name)
            if cached is not None and (cached[0] == made_from or sizes is None and
                                       cached[0][:6] == made_from[:6] and cached[0][8:] == made_from[8:]):
                # (Asked without the sources' sizes, only to know what it shows (_drawn_scenes: what stays awake):
                # the one made with them. Made again here, a leaf's projector swapped between two scenes every
                # tick, and the native engine was handed a new snapshot each time, so it drew everything again.)
                return cached[1]
            if long_side:
                k = min(1.0, long_side / max(canvas.width, canvas.height))
                canvas = canvas.model_copy(update={"width": max(2, round(canvas.width * k) // 2 * 2),
                                                   "height": max(2, round(canvas.height * k) // 2 * 2)})
            k = min(canvas.width / max(1, w), canvas.height / max(1, h)) * room
            item = SceneItem(source=source_id, x=(canvas.width - w * k) / 2, y=(canvas.height - h * k) / 2, scale=k,
                             effects=[VIEW_LOOK] if kind == "draft" else [])
            made = canvas, Scene(id=f"view:{name}", name=name, canvas=canvas_id, items=[item])
            self._view_scenes = {**self._view_scenes, name: (made_from, made)}
            return made
        return canvas, None

    def _native_views(self, taps: dict, sizes: dict) -> tuple[dict, dict]:
        """With the native engine: which views it makes. A view only recordings take (NV12: the virtual camera,
        Instant replay keeping a camera) is the engine's; one of the bloom on air rides on its canvas's outputs
        (same picture, mid transition too), any other is drawn in a canvas slot of its own. A view a screen
        watches (a projector, full-size RGBA) stays with Python. Returns (name -> (canvas, scene), canvas id ->
        names riding on it).

        The native heavy run (2026-11-17) still had Python draw and copy back the virtual camera's view and
        Instant replay's camera every frame, with NVENC waiting on it: 375-900 ms window freezes."""
        views: dict = {}
        riders: dict[str, list[str]] = {}
        active = self._collection.active_scenes
        enabled = {c.id for c in self._collection.canvases if c.enabled}
        current = self.views  # one look: set_view (any thread) swaps in a new dict
        for name in sorted(current):
            outputs = taps.get(f"view:{name}", ())
            if not outputs:
                continue
            screens = [size is None for _cb, size in outputs]
            if any(screens) and not all(screens):
                continue  # a screen and an NV12 output on one view: Python's (none does this today)
            canvas_id, kind, ref = current[name]
            if all(screens):
                # Only screens watch it (a bloom, sprig or source projector): the engine draws it in a slot of its
                # own and copies it back like a preview (_screen_view). Python's compositor drew the whole picture
                # for it every frame for as long as the projector was open, like Filters before #1095.
                if not os.environ.get("SPRIGCAST_NO_NATIVE_PROJECTOR"):
                    canvas, scene = self._view_scene(name, sizes)
                    if canvas is not None and scene is not None:
                        views[name] = (canvas, scene)
                continue
            if kind == "bloom" and canvas_id in enabled and ref == active.get(canvas_id):
                riders.setdefault(canvas_id, []).append(name)
                continue
            canvas, scene = self._view_scene(name, sizes)
            if canvas is not None and scene is not None:
                views[name] = (canvas, scene)
        for name in sorted(self._shot_views):  # a screenshot's bloom off air: the engine's, with nothing tapping it
            if name in views or name not in current:
                continue
            canvas_id, kind, ref = current[name]
            if kind == "bloom" and canvas_id in enabled and ref == active.get(canvas_id):
                continue  # on air: read from its canvas as it is
            canvas, scene = self._view_scene(name, sizes)
            if canvas is not None and scene is not None:
                views[name] = (canvas, scene)
        # Build's own pictures: the bloom being edited when it isn't the one on air, and the sprig that is open.
        # The engine draws them like any other view (Python's compositor drawing them meant it drew every sprig
        # in use a second time and had every page copied through memory: the imported garden's Build sat at 86%
        # of the graphics card, 2026-11-19).
        collection = self._collection
        editing, staged = self.editing_part, self.staged  # one look: the window opens another at any moment
        self._build_asked = {PART_VIEW: editing, **{STAGED_VIEW + c: s for c, s in staged.items() if s != active.get(c)}}
        for canvas in collection.canvases:
            scene_id = staged.get(canvas.id)
            if not canvas.enabled or scene_id is None or scene_id == active.get(canvas.id):
                continue
            scene = next((s for s in collection.scenes if s.id == scene_id), None)
            if scene is not None:
                views[STAGED_VIEW + canvas.id] = (canvas, scene)
        # Source record's copy of the bloom on air without the left-out sources: a view like any other, so its
        # frames go from the engine straight to its writer. Python's compositor drew the whole bloom a second
        # time for it every frame and copied it back, for as long as Source record ran.
        clean = self.clean_hidden
        for canvas in collection.canvases if clean and not os.environ.get("SPRIGCAST_NO_NATIVE_CLEAN") else ():
            hidden = clean.get(canvas.id)
            outputs = taps.get(f"clean:{canvas.id}", ())
            scene = collection.active_scene(canvas.id) if canvas.enabled and hidden is not None else None
            if scene is not None and outputs and all(size is not None for _cb, size in outputs):
                views[CLEAN_VIEW + canvas.id] = (canvas, self._clean_scene(canvas.id, scene, hidden))
        if editing:
            part = next((p for p in collection.part_scenes() if p.id == editing), None)
            canvas = next((c for c in collection.canvases if part is not None and c.id == part.canvas), None)
            if canvas is not None:
                views[PART_VIEW] = (canvas, part)  # the sprig itself: every item, whatever its Live state
        return views, riders

    def _clean_scene(self, canvas_id: str, scene, hidden):
        """The bloom on air without Source record's left-out sources: the same object until either changes (the
        engine takes a new snapshot when a view's scene is another object)."""
        kept = self._clean_scenes.get(canvas_id)
        if kept is None or kept[0] is not scene or kept[1] != hidden:
            kept = self._clean_scenes[canvas_id] = (scene, hidden, self._collection.hide_items(scene, set(hidden)))
        return kept[2]

    def _engine_cleans(self, native, canvas_id: str, outputs) -> str | None:
        """The engine's canvas slot that makes Source record's frames for this canvas, or None (Python draws)."""
        from sprigcast.render.native_bridge import view_key

        name = CLEAN_VIEW + canvas_id
        if native is None or not outputs or not self._engine_shows(native, name):
            return None
        key = view_key(name)
        return key if native.serves(key, self._output_keys(native, outputs)) else None

    def _engine_shows(self, native, name: str) -> bool:
        """Whether the native engine draws this view of Build's (STAGED_VIEW + canvas id, PART_VIEW) this tick:
        it was handed over and got a canvas slot."""
        from sprigcast.render.native_bridge import view_key

        return native is not None and name in self._engine_views and native.draws(view_key(name))

    def _just_opened(self, name: str, ref: str | None) -> bool:
        """Whether the window opened this sprig or bloom in Build after this tick's views were handed to the engine:
        the engine draws it from the next tick on. Python's compositor stood in for that one tick, which meant every
        sprig in use drawn and every source copied: one frame of 460 ms, 26 missed (Dew, the user's PC, 12-30)."""
        asked = self._build_asked
        return ref is not None and asked is not None and asked.get(name) != ref

    def _engine_staged(self, native, canvas, now: float) -> bool:
        """Build's edited bloom on this canvas from the native engine: its preview is the engine's picture. False
        when the engine doesn't draw it (Python's compositor does, _render_staged)."""
        from sprigcast.render.native_bridge import view_key

        name = STAGED_VIEW + canvas.id
        key, target = view_key(name), f"next:{canvas.id}"
        if not self._engine_shows(native, name):
            return native is not None and self.staged.get(canvas.id) != self._collection.active_scenes.get(canvas.id) \
                and self._just_opened(name, self.staged.get(canvas.id))
        full = (canvas.width, canvas.height)
        wanted = self.previews is None or target in self.previews
        native.watch(key, (self._preview_size(target, full) or full) if wanted else None, self.preview_fps)
        if self._preview_due(target, now):
            got = self._take_preview(native, key)
            if got is not None:
                data, w, h = got
                self.frames.setdefault(target, Mailbox()).put(Frame(target, w, h, data, now, canvas_size=full))
        return True

    def _take_preview(self, native, key: str) -> tuple | None:
        """native.take(key), into reused memory when the bridge can (take_into + a PictureRing): a new 8 MB block for
        each preview picture was fresh pages from the system every time, 30-36k page faults a second on the E2-7110
        PC in Build. The preview copies it into its own picture, then the ring fills it again."""
        into = getattr(native, "take_into", None)
        size = native.watched_size(key) if into is not None and hasattr(native, "watched_size") else None
        if size is None:
            return native.take(key)
        ring = getattr(self, "_preview_ring", None)
        if ring is None:
            from sprigcast.render.picture_ring import PictureRing

            ring = self._preview_ring = PictureRing()
        buffer = ring.get(size[0] * size[1] * 4)
        got = into(key, buffer)
        if got is None:
            return None
        w, h, _seq = got
        return (buffer if len(buffer) == w * h * 4 else memoryview(buffer)[: w * h * 4]), w, h

    def _engine_part(self, native, now: float) -> None:
        """The sprig open in Build from the native engine, at full size, as the Part editor takes it."""
        from sprigcast.render.native_bridge import view_key

        if not self._engine_shows(native, PART_VIEW):
            return
        canvas, part = self._engine_views[PART_VIEW]
        key = view_key(PART_VIEW)
        wanted = self.previews is None or "part" in self.previews
        native.watch(key, (canvas.width, canvas.height) if wanted else None, self.preview_fps)
        if self._preview_due("part", now):
            got = self._take_preview(native, key)
            if got is not None:
                data, w, h = got
                self.part_frames.put(Frame(f"part:{part.id}", w, h, data, now))

    def _rider_outputs(self, canvas_id: str, taps: dict) -> list:
        """The outputs of the views of the bloom on air that ride on this canvas (_native_views)."""
        return [tap for name in self._riders.get(canvas_id, ()) for tap in taps.get(f"view:{name}", ())]

    def _render_views(self, compositor, sizes, now: float, taps: dict, drawn: dict | None = None,
                      native=None) -> None:
        """Draw each view something taps. drawn: canvas id -> its frames, for canvases drawn this tick."""
        from sprigcast.render.native_bridge import view_key

        for name in list(self.views):
            outputs = taps.get(f"view:{name}", ())
            if not outputs or name in self._served_views:
                continue
            if native is not None and self._screen_view(native, name, outputs, now):
                continue
            if native is not None and name in self._engine_views:
                key, view_canvas = view_key(name), self._engine_views[name][0]
                keys = self._output_keys(native, outputs)
                if native.serves(key, keys):  # the engine drew it in a slot of its own: take its frames
                    native.set_outputs(key, keys, view_canvas.downscale)
                    self._native_outputs(native, SimpleNamespace(id=key), outputs)
                    continue
                native.set_outputs(key, ())
            if all(size is None for _cb, size in outputs):  # only screens watch it (a projector): ~30 fps is plenty
                due = self._view_at.get(name, -1.0) + 1 / self.preview_fps - 0.002
                if now < due:
                    self._next_preview = min(self._next_preview, due)
                    continue
                self._view_at[name] = now
                self._next_preview = min(self._next_preview, now + 1 / self.preview_fps - 0.002)
            canvas, scene = self._view_scene(name, sizes)
            if canvas is None:
                continue
            frames = self._on_air_view(name, canvas, drawn)
            if frames is not None:
                target = canvas  # the bloom on air there, drawn already this tick: no second drawing of it
            else:
                target = canvas.model_copy(update={"id": f"view:{name}"})
                compositor.render(target, scene, sizes)
                frames = {}
            for callback, nv12_size in outputs:
                frame = self._output_frame(compositor, target, callback, nv12_size, now, frames)
                if frame is None:
                    continue
                try:
                    callback(frame)
                except Exception:
                    log.exception("frame tap for view %s failed", name)

    def _screen_view(self, native, name: str, outputs, now: float) -> bool:
        """A view only screens watch (a projector), drawn by the native engine: its newest picture at full size,
        at most preview_fps times a second, handed to each of them. False when the engine doesn't draw it."""
        from sprigcast.render.native_bridge import view_key

        if not outputs or any(size is not None for _cb, size in outputs) or not self._engine_shows(native, name):
            return False
        canvas = self._engine_views[name][0]
        key = view_key(name)
        native.watch(key, (canvas.width, canvas.height), self.preview_fps)
        due = self._view_at.get(name, -1.0) + 1 / self.preview_fps - 0.002
        if now < due:
            self._next_preview = min(self._next_preview, due)
            return True
        got = native.take(key)
        if got is None:
            return True
        self._view_at[name] = now
        self._next_preview = min(self._next_preview, now + 1 / self.preview_fps - 0.002)
        data, w, h = got
        frame = Frame(key, w, h, data, now)
        for callback, _size in outputs:
            try:
                callback(frame)
            except Exception:
                log.exception("frame tap for view %s failed", name)
        return True

    def _on_air_view(self, name: str, canvas, drawn: dict | None) -> dict | None:
        """A view of the bloom on air on a canvas drawn this tick: that canvas's frames this tick, to share.

        The heavy run (2026-11-17) had SprigCast Camera show the vertical bloom on air: the view drew the whole
        bloom a second time every frame, 5-20 ms of it. The canvas's own picture is the same (mid transition
        it shows the transition, as the stream does)."""
        if not drawn or canvas.id not in drawn:
            return None
        entry = self.views.get(name)
        if entry is None:
            return None
        _canvas_id, kind, ref = entry
        if kind != "bloom" or ref != self._collection.active_scenes.get(canvas.id):
            return None
        return drawn[canvas.id]

    def stop(self, timeout: float = 2.0, wait: bool = True) -> None:
        """Stop drawing and sound. wait=False (closing the window): the render thread finishes its tick and lets
        go of the graphics card on a thread of its own, so the window isn't held up (348-392 ms on the PC,
        2026-11-16); finish_stopping() then waits for it, after the window has gone."""
        self.commands.put(Shutdown())
        if wait and self._stopping is not None:  # already stopping on its own thread
            self._stopping.join(timeout + 5.0)
        elif wait:
            self._finish(timeout)
            return
        if self._stopping is None:
            self._stopping = threading.Thread(target=self._finish, args=(timeout,), name="sprigcast-stop")
            self._stopping.start()  # not a daemon: Python waits for it before it exits, so sound closes cleanly

    def finish_stopping(self, timeout: float = 5.0) -> None:
        """Wait for a stop(wait=False) to be done."""
        if self._stopping is not None:
            self._stopping.join(timeout)

    def _finish(self, timeout: float) -> None:
        self._thread.join(timeout)
        self.mixer.stop()
        self.monitor.stop()

    # Render thread -------------------------------------------------------------

    def _run(self) -> None:
        from sprigcast.render.compositor import GraphicsError

        self._start_native()
        try:
            compositor = self._new_compositor()
        except GraphicsError as exc:  # no graphics driver, or graphics older than OpenGL 3.3
            self.events.put(EngineError(str(exc), graphics=True))
            return
        except Exception as exc:  # remote desktop without GL, ...
            self.events.put(EngineError(f"Could not start the GPU compositor: {exc}", graphics=True))
            return
        self._warm_stingers(self._collection)

        from sprigcast.core import pacing

        if pacing.raise_thread_priority():  # wake on time even while the window or a game keeps the CPU busy
            log.info("render thread priority raised")
        self._sync_sources(compositor)
        self._warm_up(compositor)
        from sprigcast.render import early_card

        early_card.close()  # macOS: the first frame is drawn, so the native engine keeps the card awake itself
        fps = drawing_fps(self._collection.canvases)
        interval = self._interval = 1.0 / fps
        self._drawing_rate = fps
        next_tick = time.perf_counter()
        render_times: deque[float] = deque(maxlen=fps)
        log.info("drawing %d times a second", fps)
        ticks, dropped, stats_at = 0, 0, time.perf_counter()
        last_problem = None
        readbacks_at = 0

        late_logged, late_held = float("-inf"), 0
        pace_before, engine_fps, engine_ms = None, None, None  # the native engine's own pace (_engine_pace)
        failed_run, reset_checked, rebuild_after = 0, 0.0, 0.0
        restarted_at, restarts = float("-inf"), 0  # graphics starts close together (GRAPHICS_RESTART_CALM_S)
        gpu = self._gpu_wait(compositor)
        card_open = getattr(compositor, "opened", True)
        gpu_waited = 0.0
        skipped_gpu, gpu_logged = 0, float("-inf")
        skipped_run, behind_since = False, float("inf")
        try:
            while True:
                woke = time.perf_counter()
                # The card finishes the last tick before any OpenGL call of this one: if it fell behind, this
                # waits without Python's lock, instead of an OpenGL call waiting with it (render/gpu_wait.py).
                gpu_waited = gpu.wait() if gpu is not None else 0.0
                if gpu is not None and gpu.behind and woke - behind_since < GPU_SKIP_MAX_S:
                    # The card hasn't finished the tick before last: draw nothing new this tick (the window,
                    # sound and encoders carry on; outputs keep their last picture) and look again next tick.
                    if not skipped_run:
                        behind_since = woke
                    skipped_run = True
                    skipped_gpu += 1
                    dropped += 1
                    next_tick += interval
                    now = time.perf_counter()
                    if now < next_tick:
                        time.sleep(next_tick - now)
                    else:
                        next_tick = now
                    if skipped_gpu == 1 or now - gpu_logged >= LATE_LOG_EVERY_S:
                        gpu_logged = now
                        log.info("graphics card busy: waiting for it without drawing (%d ticks so far)",
                                 skipped_gpu)
                    continue
                if not (gpu is not None and gpu.behind):
                    skipped_run, behind_since = False, float("inf")
                if not self._drain_commands(compositor):
                    break
                started = time.perf_counter()
                pacing.busy_begin("render")  # a tick that runs long: the stall watch notes where it was
                try:
                    self._tick(compositor, started)
                    failed_run = 0
                    pacing.frame_ended()  # housekeeping on the window's thread waits for this (pacing.at_frame_end)
                except Exception as exc:  # one bad frame must not end rendering for the whole session
                    failed_run += 1
                    problem = f"{type(exc).__name__}: {exc}"
                    if problem != last_problem:
                        last_problem = problem
                        log.exception("a frame failed to render")
                        self.events.put(EngineError(f"A frame failed to render: {problem}"))
                if started - reset_checked >= 1.0 or failed_run >= GRAPHICS_LOST_TICKS:
                    reset_checked = started
                    if (failed_run >= GRAPHICS_LOST_TICKS or self._graphics_reset(compositor)) \
                            and started >= rebuild_after:
                        fresh = self._restart_graphics(compositor, gpu)
                        if fresh is None:
                            rebuild_after = started + GRAPHICS_RETRY_S
                        else:
                            compositor, gpu = fresh
                            card_open = getattr(compositor, "opened", True)
                            failed_run, last_problem = 0, None
                            restarts = restarts + 1 if started - restarted_at < GRAPHICS_RESTART_CALM_S else 1
                            restarted_at = started
                            rebuild_after = started + min(GRAPHICS_RESTART_MAX_S, GRAPHICS_RETRY_S * 2 ** (restarts - 1))
                            continue
                if gpu is None and not card_open and getattr(compositor, "opened", True):
                    gpu, card_open = self._gpu_wait(compositor), True  # Python's drawing just started
                if gpu is not None:
                    gpu.mark()
                held_at = pacing.busy_end("render")
                render_times.append(time.perf_counter() - started)
                ticks += 1

                next_tick += interval
                now = time.perf_counter()
                if now > next_tick:
                    # Running behind. A little late: render the next tick straight away and stay on the
                    # grid, so recordings get evenly spaced frames. A whole tick or more late: skip the
                    # missed ticks (no burst to catch up) and count them, still keeping the grid's phase.
                    missed = int((now - next_tick) / interval)
                    if missed:
                        carried = self._engine_pace() is not None  # the engine's frames went on without this tick
                        if not carried:
                            dropped += missed
                        late_held += 1
                        # Say where the time went: the first late frame, then at most one every 10 s
                        # (878 lines on 2026-11-15), with how many were let go since.
                        if gpu_waited >= GPU_STALL_S:  # the card stopped for the whole app: see who used it
                            from sprigcast.app.gpu_usage import log_gpu_users_later

                            log_gpu_users_later(1000 * gpu_waited)
                        woke_late = max(0.0, woke - (next_tick - interval))
                        if now - late_logged >= LATE_LOG_EVERY_S:
                            late_logged = now
                            # No frame lost and Python woke under a frame late: nothing to see (Maple's Mac log, 0.6
                            # build 3: 188 such lines, 67 under 10 ms), kept for a debug log.
                            # Carried ticks under LATE_CARRIED_SAY_S stay in the debug log too: a frame late was still
                            # 1,431 lines on Maple's Mac (build 9), none of them a frame lost.
                            log.log(logging.INFO if not carried or woke_late >= max(interval, LATE_CARRIED_SAY_S)
                                    else logging.DEBUG,
                                    "%s (%d missed): woke %.1f ms late, %scommands %.1f ms, frame %.1f ms%s%s%s%s",
                                    LATE_CARRIED if carried else "late frame",
                                    missed, 1000 * woke_late,
                                    f"graphics card behind {1000 * gpu_waited:.1f} ms, " if gpu_waited >= 0.001
                                    else "",
                                    1000 * (started - woke - gpu_waited), 1000 * (render_times[-1]), self._where(),
                                    pacing.pause_since(next_tick - 2 * interval),
                                    f"; held up at {held_at}" if held_at else "",
                                    f"; {late_held - 1} more late since the last line" if late_held > 1 else "")
                            late_held = 0
                        next_tick += missed * interval
                else:
                    # Python 3.11+ sleeps with a high-resolution timer on Windows: no need to spin.
                    time.sleep(next_tick - now)

                if now - stats_at >= 1.0:
                    wanted = drawing_fps(self._collection.canvases)
                    if wanted != fps:  # a canvas's frame rate changed, or one was turned on or off
                        log.info("drawing %d times a second (was %d)", wanted, fps)
                        fps, interval = wanted, 1.0 / wanted
                        self._interval = interval
                        render_times = deque(render_times, maxlen=fps)
                        self._follow_rate(fps)
                    avg_ms = 1000 * sum(render_times) / max(1, len(render_times))
                    shown_fps = ticks / (now - stats_at)
                    pace = self._engine_pace()
                    rate = engine_rate(pace, pace_before)
                    if pace is None:
                        engine_fps = engine_ms = None
                    elif rate is not None:
                        engine_fps, engine_ms = rate[0], rate[1]
                        dropped += rate[2]
                    pace_before = pace
                    if engine_fps is not None:  # the frames the stream gets: the engine's, not this thread's ticks
                        shown_fps, avg_ms = engine_fps, engine_ms
                    self.late_ticks = dropped  # for a recording's own count (RecordingSession.missed)
                    native = self._native
                    self.events.put(Stats(fps=shown_fps, render_ms=avg_ms, dropped_ticks=dropped,
                                          readbacks=(self.readbacks - readbacks_at) / (now - stats_at),
                                          preview_fps=getattr(native, "preview_cap_fps", 0)
                                          if native is not None and not native.failed else 0))
                    readbacks_at = self.readbacks
                    self._report_sources()
                    ticks, stats_at = 0, now
                elif self._box_changed:  # an alert of another size: its places move before it shows
                    self._report_sources()
        finally:
            with self._warm_lock:
                self._ending = True
            for canvas_id in list(self._transitions):
                self._finish_transition(canvas_id, compositor)
            with self._warm_lock:
                warm, self._warm = list(self._warm.values()), {}
            for player in warm:
                player.close()
            retire.stop_all(list(self._sources.values()), CLOSE_ALL_S)  # side by side, not one after another
            if gpu is not None:
                gpu.release()
            compositor.release()
            if self._again is not None:
                self._again.drop()
                self._again = None
            if self._native is not None:
                from sprigcast.render import gpu_share

                gpu_share.set_native(None)
                self._native.close()
                self._native = None

    def _start_native(self) -> None:
        from sprigcast import sprigcore

        if not sprigcore.use_native():
            return
        from sprigcast.render.native_bridge import NativeCanvases

        try:
            self._use_native(NativeCanvases(self._collection))
        except Exception as exc:  # no native engine: Python's compositor draws everything
            log.warning("native engine: couldn't start (%s); the Python compositor draws everything", exc)
        sprigcore.drain_log()

    def _use_native(self, native) -> None:
        self._native = native
        native.on_stop = self._engine_stopped
        from sprigcast.render import gpu_share

        gpu_share.set_native(native)  # encoders opened from now on take its frames on the card
        from sprigcast.core import memory_map

        memory_map.engine_holds = lambda: native.engine.memory_note()  # what the memory map line says it holds

    def _engine_stopped(self, why: str) -> bool:
        """The engine gave up (NativeCanvases.fail). True when it's started again: every picture it had been sent and
        that Python still has is kept for the next one."""
        from sprigcast.render import native_again

        if self._again is not None or not native_again.allowed(self._engine_starts, time.monotonic(), why):
            return False
        waiting = getattr(self._drawing_on, "textures", None) or {}
        pictures = {sid: (one.frame, one.order, one.layout) for sid, one in list(waiting.items())
                    if getattr(one, "frame", None) is not None and hasattr(one, "order")}
        pictures.update(list(self._held_back.items()))
        self._again = native_again.Again(self._native, self._collection, pictures, len(self._engine_starts))
        self._engine_starts.append(time.monotonic())
        return True

    def _engine_again(self, compositor, now: float) -> bool:
        """The engine stopped: take over its replacement once that's ready. True while this tick waits for it (the
        last picture stays, a stream and a recording repeat it): that's shorter than opening Python's drawing."""
        again = self._again
        if not again.ready():
            return again.worth_waiting()
        self._again = None
        if again.native is None:
            from sprigcast.render import native_again

            if native_again.allowed(self._engine_starts, time.monotonic(), again.problem):
                self._again = native_again.Again(None, self._collection, again.pictures, len(self._engine_starts))
                self._engine_starts.append(time.monotonic())
            else:
                from sprigcast import sprigcore

                sprigcore.note_engine_failed(again.problem)
            return False
        for canvas_id in list(self._transitions):
            self._finish_transition(canvas_id, compositor)
        with self._taps_lock:
            takers = [callback for callbacks in self._taps.values() for callback, _size in callbacks]
        for taker in takers:  # an encoder on the last engine's device can't take this one's textures
            owner = getattr(taker, "__self__", None)
            writer = getattr(owner, "writer", None)
            if getattr(writer, "on_card", False) and hasattr(owner, "card_lost"):
                owner.card_lost("the engine started again", back=True)
        self._use_native(again.native)
        self._follow_rate(self._drawing_rate or again.native.fps)
        self._worn = WornFeed()
        self._caught.clear()
        textures = getattr(compositor, "textures", {})
        for source_id, source in list(self._sources.items()):
            if source_id in again.pictures or getattr(source, "engine_player", None) is not None \
                    or source_id not in textures or now - self._painting.get(source_id, float("-inf")) < REST_CALM_S \
                    or (source.asleep and not getattr(source, "keeps_picture", False)):
                continue
            self._retire(source)  # its picture came once and only the card had it: opened again, it sends it again
            del self._sources[source_id]
        for source_id, (frame, order, layout) in again.pictures.items():
            source = self._sources.get(source_id)
            if source is not None:
                self._to_engine(self._native, source_id, source, frame, order, layout)
                self._held_back.setdefault(source_id, (frame, order, layout))
        self._sync_sources(compositor)
        self._stirred = True
        log.warning("Sapwood started again %.1f s after it stopped (%s)", again.took(), again.why)
        return False

    @staticmethod
    def _to_engine(native, source_id: str, source, frame, order: str, layout) -> None:
        if isinstance(frame, drawn.Drawn):
            native.draw_list(source_id, frame)
        else:
            # (One color is a few pixels stretched over its size: the engine has to be told the size,
            # or it draws a 2 x 2 dot. Python's compositor knows it from the layout.)
            stretched = size_of(source) if getattr(source, "stretched", False) else None
            native.upload(source_id, frame, order, layout or stretched)

    def _new_compositor(self):
        """Python's compositor, on this thread (its OpenGL context lives here). Beside a working native engine it opens
        the graphics card only when it first has something to draw; SPRIGCAST_BACKUP_ENGINE_AT_START=1: at once, as
        before."""
        from sprigcast.render import compositor

        native = getattr(self, "_native", None)
        if native is None or native.failed or os.environ.get("SPRIGCAST_BACKUP_ENGINE_AT_START") == "1":
            return compositor.Compositor()
        from sprigcast import sprigcore

        compositor.name_card(sprigcore.drawing_card())
        return compositor.LateCompositor()

    @staticmethod
    def _graphics_reset(compositor) -> bool:
        """Has the graphics driver reset under this context (OpenGL's own reset status, where it says)?"""
        if not getattr(compositor, "opened", True):
            return False  # (LateCompositor: there is no context to be reset, and looking at .gl would make one)
        gl = getattr(compositor, "gl", None)
        status = getattr(gl, "reset_status", None)
        return bool(status and status())

    def _restart_graphics(self, compositor, gpu):
        """The graphics driver reset (a driver update, a game crashing the card, Windows' hang recovery): every
        texture and target on the card is gone. Like OBS rebuilding its device, start the graphics again and
        have every source send its picture afresh, instead of a black canvas until SprigCast restarts.
        Returns (compositor, gpu wait) or None when the card can't start yet (tried again shortly)."""
        log.warning("graphics driver reset: starting the graphics again")
        for step in (lambda: [self._finish_transition(c, compositor) for c in list(self._transitions)],
                     lambda: gpu.release() if gpu is not None else None,
                     compositor.release,
                     lambda: compositor.ctx.release() if getattr(compositor, "opened", True) else None):
            try:
                step()
            except Exception:  # noqa: BLE001 (the old context is gone: letting go of it may fail too)
                pass
        try:
            fresh = self._new_compositor()
        except Exception as exc:  # noqa: BLE001
            log.warning("graphics didn't start again yet: %s", exc)
            return None
        for source in list(self._sources.values()):  # pictures that only come once (images, text) come again
            self._retire(source)
        self._sources.clear()
        for held in (self._last_shown, self._failing, self._failed_said, self._camera_wait, self._slept_at,
                     self._caught, self._missed, self._held_back):
            held.clear()  # the held-back pictures too: one that broke the copy must not break the new graphics
        self._part_textures, self._parts_used = {}, set()
        try:
            self._sync_sources(fresh)
            self._warm_up(fresh)
        except Exception:  # noqa: BLE001 (the next ticks try again, and restart again if they keep failing)
            log.exception("graphics: setting the picture up again failed")
        self.events.put(EngineError("The graphics card restarted. SprigCast set the picture up again."))
        return fresh, self._gpu_wait(fresh)

    @staticmethod
    def _gpu_wait(compositor):
        """Fences for this thread's OpenGL context, or None (a test stand-in, or no sync objects)."""
        if not getattr(compositor, "opened", True):
            return None  # Python draws nothing yet (LateCompositor): the loop asks again once it does
        import moderngl

        if not isinstance(getattr(compositor, "ctx", None), moderngl.Context):
            return None
        from sprigcast.render.gpu_wait import GpuWait

        gpu = GpuWait()
        return gpu if gpu.ok else None

    def _drain_commands(self, compositor) -> bool:
        while True:
            try:
                command = self.commands.get_nowait()
            except queue.Empty:
                return True
            if isinstance(command, Shutdown):
                return False
            self._stirred = True
            if isinstance(command, UpdateSourceSettings):
                self._update_settings(command.settings)
                continue
            if isinstance(command, SwitchBlooms):
                self._switch_blooms(command.active_scenes)
                continue
            if isinstance(command, ReplaceCollection):
                # A drag sends a new collection on every mouse move: only the newest one matters, so
                # skip straight to it instead of rebuilding sources for each (that backlog was the lag).
                settings_after: list = []  # settings sent after the collection taken: applied on top of it
                while True:
                    try:
                        newer = self.commands.get_nowait()
                    except queue.Empty:
                        break
                    if isinstance(newer, Shutdown):
                        return False
                    if isinstance(newer, ReplaceCollection):
                        another = command.another_garden or newer.another_garden
                        command, settings_after = newer, []
                        command.another_garden = another
                    elif isinstance(newer, UpdateSourceSettings):
                        settings_after.append(newer.settings)
                    elif isinstance(newer, SwitchBlooms):  # a switch after it: the newest collection, switched
                        command = ReplaceCollection(command.collection.model_copy(
                            update={"active_scenes": dict(newer.active_scenes)}), command.another_garden)
                went_on_air = self._went_on_air(self._collection, command.collection)
                eye_opened = self._eye_opened(self._collection, command.collection)
                if command.another_garden:
                    self._leave_garden()
                else:
                    self._start_transitions(self._collection, command.collection)
                self._start_state_fades(self._collection, command.collection)
                self._start_leaf_moves(self._collection, command.collection)
                self._collection = command.collection
                self._warm_stingers(self._collection)
                for canvas in self._collection.canvases:
                    self.frames.setdefault(canvas.id, Mailbox())
                self._sync_sources(compositor)
                self._reload_on_air(went_on_air)
                self._refresh_shown(eye_opened - went_on_air)
                for settings in settings_after:
                    self._update_settings(settings)

    def _switch_blooms(self, active_scenes: dict[str, str]) -> None:
        """SwitchBlooms: what a collection replace does for a switch, less comparing every source (none changed)."""
        old = self._collection
        new = old.model_copy(update={"active_scenes": dict(active_scenes)})
        went_on_air = self._went_on_air(old, new)
        self._start_transitions(old, new)
        self._start_state_fades(old, new)
        self._start_leaf_moves(old, new)
        self._collection = new
        self._warm_stingers(new)
        self.mixer.bloom_out = self._quiet_now(new)  # sound per bloom, and sounds of blooms off air
        self._follow_blooms()
        self._reload_on_air(went_on_air)

    def hear(self, source_id: str | None) -> None:
        """A plugin's preview playing in Build (any thread): its sound is heard even when its bloom isn't the one on
        air. None: over."""
        self.previewing = source_id
        self.mixer.bloom_out = self._quiet_now(self._collection)

    def _quiet_now(self, collection) -> frozenset[str]:
        quiet = collection.sounds_quiet_now()
        return quiet - {self.previewing} if self.previewing in quiet else quiet

    def _follow_blooms(self) -> None:
        """A video, image or colour set to change by bloom takes the bloom now on air's file or colour."""
        from sprigcast.core.scene import PER_BLOOM_ON

        for config in self._collection.sources:
            if not config.settings.get(PER_BLOOM_ON):
                continue
            source = self._sources.get(config.id)
            settings = self._collection.bloom_settings(config)
            if source is not None and source.settings != settings:
                log.info("source %s: the bloom on air sets its %s", config.id,
                         "color" if config.kind == "color" else "file")
                self._safely(config.id, source, "update", source.update, settings)

    def _update_settings(self, settings: dict[str, dict]) -> None:
        """UpdateSourceSettings: these sources' settings in the engine's copy of the collection, and to the sources."""
        configs = {s.id: s for s in self._collection.sources}
        for source_id, new in settings.items():
            config = configs.get(source_id)
            if config is None:
                continue
            config.settings = dict(new)
            source = self._sources.get(source_id)
            wanted = self._collection.bloom_settings(config)
            if source is not None and source.settings != wanted:
                self._safely(source_id, source, "update", source.update, wanted)
        self._plan = None  # a placement's hidden items are settings too (see _sprig_plan)

    @staticmethod
    def _on_air_sources(collection: SceneCollection, canvas_id: str | None = None) -> set[str]:
        """Sources in the blooms on air now (in one canvas, or all), and in the sprigs inside them."""
        stack = [s for s in (collection.active_scene(c.id) for c in collection.canvases
                             if c.enabled and (canvas_id is None or c.id == canvas_id)) if s]
        seen, found = {s.id for s in stack}, set()
        while stack:
            scene = stack.pop()
            found.update(item.source for item in scene.items)
            for inner in collection.inner_shapes(scene):
                if inner.id not in seen:
                    seen.add(inner.id)
                    stack.append(inner)
        return found

    def _went_on_air(self, old: SceneCollection, new: SceneCollection) -> set[str]:
        """Sources that a bloom switch just put on air (not ones that were on air already)."""
        if old.active_scenes == new.active_scenes:
            return set()
        return self._on_air_sources(new) - self._on_air_sources(old)

    @staticmethod
    def _eye_opened(old: SceneCollection, new: SceneCollection) -> set[str]:
        """Sources whose leaf was just shown again: in some bloom or sprig its eye was off and is on now."""
        before = {scene.id: scene for scene in old.scenes}
        opened: set[str] = set()
        for scene in new.scenes:
            was = before.get(scene.id)
            if was is None:
                continue
            seen = {item.source for item in was.items if item.visible}
            hidden = {item.source for item in was.items} - seen
            opened.update(item.source for item in scene.items if item.visible and item.source in hidden)
        return opened

    def _refresh_shown(self, source_ids: set[str]) -> None:
        """Hiding a leaf and showing it again starts its source afresh (user 2026-11-28): a web page loads again,
        whatever "Reload when on air" says. (A video already starts over or carries on by its own "When shown"
        setting, and a page that was put to sleep while hidden loads anew as it wakes.)"""
        for source_id in source_ids:
            source = self._sources.get(source_id)
            reload = getattr(source, "reload", None)
            if reload is None:
                continue
            try:
                reload()
            except Exception as exc:  # a plugin's source: never stop the render loop for it
                log.warning("source %s reload failed: %s", source_id, exc)

    def _reload_on_air(self, source_ids: set[str]) -> None:
        """Web pages with "Reload when on air" load again as their bloom goes on air."""
        for source_id in source_ids:
            source = self._sources.get(source_id)
            if source is not None and source.settings.get("reload_on_air") and hasattr(source, "reload"):
                source.reload()

    def _leave_garden(self) -> None:
        """A garden switch: a cut. No old bloom fades out or waits on screen: its leaf ids are the new garden's now."""
        for canvas_id in list(self._transitions):
            self._finish_transition(canvas_id)
        self._waking.clear()

    def _start_transitions(self, old: SceneCollection, new: SceneCollection) -> None:
        """When a canvas's active scene changes, run the transition from the scene it showed until now."""
        started: dict[str, StingerPlayer] = {}  # canvases switching together share one player per clip
        for canvas in new.canvases:
            before, after = old.active_scenes.get(canvas.id), new.active_scenes.get(canvas.id)
            if before == after or before is None:
                continue
            transition = new.transition_for(before, after)
            self._finish_transition(canvas.id)
            outgoing = next((s for s in old.scenes if s.id == before), None)
            incoming = next((s for s in new.scenes if s.id == after), None)
            log.info("on air on %s: %r (was %r), %s", canvas.id, getattr(incoming, "name", after),
                     getattr(outgoing, "name", before), transition.kind)
            self._wait_for_waking(canvas.id, outgoing, new, after)
            if outgoing is None or transition.kind == "cut":
                continue
            now = time.perf_counter()
            if transition.kind == "stinger":
                path = stinger_path(transition, canvas)
                if path:
                    player = started.get(path)
                    if player is None:
                        player = started[path] = self._new_stinger(path, transition, new)
                    self._transitions[canvas.id] = Running(outgoing, None, 0.0, transition, stinger=player)
                    continue
                transition = transition.model_copy(update={"kind": "fade"})  # no clip picked yet
            if transition.duration_ms <= 0:
                continue
            wipe_map = transition.wipe_image if transition.kind == "wipe" and transition.wipe_image else ""
            if wipe_map and self._wipe_map(wipe_map) is None:
                wipe_map = ""
            self._transitions[canvas.id] = Running(outgoing, now, transition.duration_ms / 1000, transition,
                                                   wipe_map=wipe_map)

    def _wait_for_waking(self, canvas_id: str, outgoing, collection: SceneCollection, scene_id: str) -> None:
        """Switching to a bloom with a closed camera (or a slow_wake source, like a PNGtuber loading its pictures
        again, a closed video, or a web page loading again: its first paint, not the clear placeholder, counts
        through `first_picture`): keep showing the old bloom until it has a picture
        (at most WAKE_WAIT_S), so the cut or transition lands on the camera, not on an empty spot."""
        self._waking.pop(canvas_id, None)
        scene = next((s for s in collection.scenes if s.id == scene_id), None)
        if scene is None or outgoing is None:
            return
        stack, seen, ids = [scene], {scene.id}, set()
        while stack:
            shown = stack.pop()
            ids.update(item.source for item in shown.items if item.visible)
            for inner in collection.inner_shapes(shown):
                if inner.id not in seen:
                    seen.add(inner.id)
                    stack.append(inner)
        asleep = {sid for sid in ids if (src := self._sources.get(sid)) is not None and src.asleep
                  and (src.kind == "camera" or getattr(src, "slow_wake", False) or sid in self._had_picture)}
        if asleep:
            self._waking[canvas_id] = (outgoing, time.perf_counter() + WAKE_WAIT_S, asleep)

    def _switch_waits(self, compositor, canvas_id: str, now: float) -> bool:
        """True while a switch on this canvas still waits for a picture (see _still_waking)."""
        waiting = self._waking.get(canvas_id)
        if waiting is None:
            return False
        _outgoing, give_up, ids = waiting
        return now < give_up and not all(self._has_picture(compositor, sid) for sid in ids)

    def _has_picture(self, compositor, source_id: str) -> bool:
        """A source a switch waits for has its picture: in Python's compositor, or (a capture the engine does
        itself) in the engine, which then draws the switch without Python ever getting a copy."""
        source = self._sources.get(source_id)
        if source_id in compositor.textures and getattr(source, "first_picture", True):
            return True
        return self._native is not None and not self._native.failed and (
            hasattr(type(source), "engine_shows") and bool(source.engine_shows))

    def _still_waking(self, compositor, canvas_id: str, now: float):
        """The scene to keep showing while a switch waits for a camera to open, or None to go ahead."""
        waiting = self._waking.get(canvas_id)
        if waiting is None:
            return None
        if canvas_id in self._sprigs_held or self._switch_waits(compositor, canvas_id, now):
            return waiting[0]  # (held when its sprigs were left out this tick: shown the next, sprigs drawn)
        del self._waking[canvas_id]
        running = self._transitions.get(canvas_id)
        if running is not None and running.began is not None:
            running.began = now  # the transition starts now that the camera is there
        return None

    @staticmethod
    def _stinger_key(path: str, transition, collection: SceneCollection) -> tuple:
        """(path, limit, gain): what a stinger player is opened with."""
        width = max(c.width for c in collection.canvases)
        height = max(c.height for c in collection.canvases)
        matte = transition.stinger.matte
        limit = (width * (2 if matte == "right" else 1), height * (2 if matte == "below" else 1))
        sting = transition.stinger
        gain = 0.0 if sting.muted else 10 ** (sting.volume_db / 20)
        return path, limit, gain

    def _new_stinger(self, path: str, transition, collection: SceneCollection) -> StingerPlayer:
        key = self._stinger_key(path, transition, collection)
        with self._warm_lock:
            player = self._warm.pop(key, None)
        if player is not None and player.error is None and getattr(player, "stamp", None) == file_stamp(path):
            return player  # opened ahead: its first pictures are waiting
        if player is not None:
            player.close()
        player = open_stinger(*key)
        player.start()
        return player

    def _warm_stingers(self, collection: SceneCollection) -> None:
        """Open the stinger clips this collection can play ahead of time, paused with their first pictures decoded.

        Opened at the switch, the clip's file, decoder and first pictures all came at once with the bloom's cameras
        waking, on a PC already busy (2026-11-21: "the stinger is a bit spotty, a slight slow down"). Opened ahead,
        the switch starts from pictures already waiting; a clip used is opened again for the next switch."""
        if self._ending or not collection.canvases:
            return
        wanted: list[tuple] = []
        for transition in [collection.transition, *(rule.transition for rule in collection.transition_rules)]:
            if transition.kind != "stinger":
                continue
            for canvas in collection.canvases:
                path = stinger_path(transition, canvas) if getattr(canvas, "enabled", True) else ""
                key = self._stinger_key(path, transition, collection) if path else None
                if key is not None and key not in wanted:
                    wanted.append(key)
        wanted = wanted[:WARM_STINGERS]
        with self._warm_lock:
            self._warm_wanted = wanted
            unwanted = [self._warm.pop(k) for k in [k for k in self._warm if k not in wanted]]
            missing = [k for k in wanted if k not in self._warm and k not in self._warming]
            for key in missing:
                # Opened on a thread of its own: opened here, right after a switch took the warm one, the clip's file
                # and decoder held the switch frame (PC live 2026-11-21: "commands 31.4 ms" at a switch).
                thread = self._warming[key] = threading.Thread(target=self._open_warm, args=(key,),
                                                               name="sprigcast-stinger-ahead", daemon=True)
                thread.start()
        for player in unwanted:
            player.close()

    def _open_warm(self, key: tuple) -> None:
        player = None
        try:
            stamp = file_stamp(key[0])  # before opening: a file swapped while it opens counts as changed
            player = open_stinger(*key)
            player.stamp = stamp
            player.start()
        except Exception as exc:  # noqa: BLE001 (opened at the switch instead)
            log.warning("stinger %s couldn't be opened ahead: %s", key[0], exc)
        with self._warm_lock:
            self._warming.pop(key, None)
            keep = player is not None and not self._ending and key in self._warm_wanted and key not in self._warm
            if keep:
                self._warm[key] = player
        if player is not None and not keep:
            player.close()

    def _wait_warm(self, timeout: float = 5.0) -> None:
        """Until the stingers being opened ahead are open (tests)."""
        with self._warm_lock:
            threads = list(self._warming.values())
        for thread in threads:
            thread.join(timeout)

    def _wipe_map(self, path: str) -> np.ndarray | None:
        """A wipe image as a small grey RGB picture (it is a soft gradient: 960 px wide is plenty)."""
        if path not in self._wipe_maps:
            try:
                from PIL import Image

                with Image.open(path) as image:
                    image = image.convert("L")
                    image.thumbnail((960, 960))
                    self._wipe_maps[path] = np.asarray(image.convert("RGB"))
            except Exception as exc:
                log.warning("wipe image %s could not be read: %s", path, exc)
                return None
        return self._wipe_maps[path]

    def _finish_transition(self, canvas_id: str, compositor=None) -> None:
        running = self._transitions.pop(canvas_id, None)
        if running is None:
            return
        free = [("canvas", canvas_id)]
        player = running.stinger
        if player is not None and not any(r.stinger is player for r in self._transitions.values()):
            self.mixer.remove_extra(player)
            player.close()
            free.append(("texture", player.id))
            self._warm_stingers(self._collection)  # ready for the next switch
        if running.wipe_map and not any(r.wipe_map == running.wipe_map for r in self._transitions.values()):
            free.append(("texture", f"wipe:{running.wipe_map}"))
        if compositor is None:  # called from a command: free them on the next tick, unless reused by then
            self._release_later += free
            return
        for what, key in free:
            if what == "canvas":
                compositor.end_transition(key)
            else:
                compositor.forget(key)

    def _release_unused(self, compositor) -> None:
        later, self._release_later = self._release_later, []
        busy_textures = {r.stinger.id for r in self._transitions.values() if r.stinger is not None}
        busy_textures |= {f"wipe:{r.wipe_map}" for r in self._transitions.values() if r.wipe_map}
        for what, key in later:
            if what == "canvas" and key not in self._transitions:
                compositor.end_transition(key)
            elif what == "texture" and key not in busy_textures:
                compositor.forget(key)

    def _transition_step(self, compositor, canvas_id: str, now: float) -> dict | None:
        """Advance a canvas's transition. Returns the extra render arguments, or None when there is none."""
        running = self._transitions.get(canvas_id)
        if running is None:
            return None
        player = running.stinger
        if player is not None and running.began is None:
            if player.ready.is_set() and player.error is None:
                for other in self._transitions.values():  # canvases sharing the clip start together
                    if other.stinger is player:
                        other.began, other.duration = now, player.duration
                self.mixer.add_extra(player)
            elif player.ready.is_set() or now - running.queued > STINGER_WAIT_S:
                # The clip would not open: fall back to a quick fade so the switch still happens.
                fade = running.settings.model_copy(update={"kind": "fade"})
                running.settings, running.stinger, running.began = fade, None, now
                running.duration = max(0.05, fade.duration_ms / 1000)
                if not any(r.stinger is player for r in self._transitions.values()):
                    player.close()
            else:
                return {"previous": running.outgoing, "progress": 0.0, "transition": running.settings}
        elapsed = now - running.began
        progress = elapsed / running.duration
        if progress >= 1.0:
            self._finish_transition(canvas_id, compositor)
            return None
        extra = {"previous": running.outgoing, "progress": max(0.0, progress), "transition": running.settings}
        if running.stinger is None and running.settings.kind in EASED_KINDS:
            # How it speeds up and settles, the same curves as the Move's (the engine does the same when it times
            # one itself: sc_transition.easing). A spring's overshoot is held at the end.
            extra["progress"] = min(1.0, max(0.0, move.ease(running.settings.easing, progress)))
        if running.settings.kind == "move":
            canvas = next((c for c in self._collection.canvases if c.id == canvas_id), None)
            if canvas is not None:
                extra["move"] = partial(self._move_frame, running, canvas, max(0.0, progress))
        if running.stinger is not None:
            from sprigcast.render.native_bridge import native_transition

            native = self._native
            if native is not None and not native.failed and native_transition(running):
                running.stinger.play()  # the engine draws the clip from its player: no picture comes through here
                extra["engine_stinger"] = True
            else:
                frame = running.stinger.frame_at(elapsed)
                if frame is not None:
                    compositor.upload(running.stinger.id, frame, running.stinger.channel_order)
            extra["overlay"] = running.stinger.id
            extra["cut"] = elapsed >= running.settings.stinger.cut_ms / 1000
        if running.wipe_map:
            key = f"wipe:{running.wipe_map}"
            if key not in compositor.textures:
                picture = self._wipe_map(running.wipe_map)
                if picture is not None:
                    compositor.upload(key, picture, "RGB")
            extra["wipe_map"] = key
        return extra

    def _start_state_fades(self, old: SceneCollection, new: SceneCollection) -> None:
        """When a sprig switches state, fade the items it shows or hides instead of popping them."""
        before = {p.id: p for p in old.parts()}
        for part in new.parts():
            was = before.get(part.id)
            if was is None:
                continue
            old_hidden, new_hidden = old.state_hidden(was), new.state_hidden(part)
            if old_hidden != new_hidden:
                self._state_fades[part.id] = (time.perf_counter(), old_hidden, new_hidden)

    def _start_leaf_moves(self, old: SceneCollection, new: SceneCollection) -> None:
        """A leaf shown or hidden (its eye, a hotkey, a Seed, the API, a sprig's state) with a Show or Hide
        Transition plays it. Only sprigs that exist on both sides; a new garden plays nothing."""
        now = time.perf_counter()
        before = {p.id: p for p in old.parts()}
        for part in new.parts():
            was = before.get(part.id)
            if was is None:
                continue
            old_hidden, new_hidden = old.state_hidden(was), new.state_hidden(part)
            seen_before = {i.source: i.visible and i.source not in old_hidden for i in was.items}
            for item in part.items:
                if item.source not in seen_before:
                    continue
                shown_now = item.visible and item.source not in new_hidden
                if shown_now == seen_before[item.source]:
                    continue
                how = item.show_transition if shown_now else item.hide_transition
                key = (part.id, item.source)
                if how is None or not how.plays:
                    self._leaf_moves.pop(key, None)
                    continue
                started = now
                running = self._leaf_moves.get(key)
                if running is not None:  # turned back half way: carries on from where it is
                    gone = min(1.0, (now - running[0]) / max(0.001, running[2].duration_ms / 1000))
                    started = now - (1.0 - gone) * how.duration_ms / 1000
                self._leaf_moves[key] = (started, shown_now, how)

    def _triggered(self, source_id: str, frame, showing: bool):
        """A plugin overlay started showing something (an alert, an event) or went back to nothing: each leaf
        placing it plays its Show or Hide Transition, with no hiding by hand (user 2026-12-09). While it hides,
        its last picture stays up: the empty frame is held until the transition ends (_hold_clear)."""
        now = time.perf_counter()
        longest = 0.0
        for part in self._collection.parts():
            hidden = self._collection.state_hidden(part)
            for item in part.items:
                if item.source != source_id or not item.visible or item.source in hidden:
                    continue
                how = item.show_transition if showing else item.hide_transition
                if how is None or not how.plays:
                    continue
                self._leaf_moves[(part.id, source_id)] = (now, showing, how)
                longest = max(longest, how.duration_ms / 1000)
        if showing:
            self._held_clears.pop(source_id, None)
        elif longest > 0.0:
            self._held_clears[source_id] = (frame, now + longest)
            return None  # the last picture stays while it goes
        return frame

    def _hold_clear(self, source_id: str, frame):
        """The empty frame of a plugin playing its Hide Transition, handed over once the transition is done."""
        held = self._held_clears.get(source_id)
        if held is None:
            return frame
        if frame is not None and type(frame) is not _Clear:  # showing again: the new picture wins
            self._held_clears.pop(source_id, None)
            return frame
        if time.perf_counter() >= held[1]:
            del self._held_clears[source_id]
            return held[0]
        return None

    def _leaf_view(self, collection: SceneCollection, layout, view, fades):
        """The leaves of this sprig layout that are mid Show/Hide Transition, drawn where the transition has them
        now. A hiding leaf is drawn (its eye already off) until its transition ends."""
        main = collection.main_part(layout)
        moving = {sid: v for (pid, sid), v in self._leaf_moves.items() if pid == main.id}
        if not moving:
            return view, fades
        now = time.perf_counter()
        canvas = next((c for c in collection.canvases if c.id == layout.canvas), None)
        cw, ch = (canvas.width, canvas.height) if canvas is not None else (1920, 1080)
        fades = dict(fades or {})
        items = []
        for item in view.items:
            move = moving.get(item.source)
            if move is None:
                items.append(item)
                continue
            started, showing, how = move
            t = (now - started) / max(0.001, how.duration_ms / 1000)
            if t >= 1.0:
                self._leaf_moves.pop((main.id, item.source), None)
                items.append(item)
                continue
            t = max(0.0, t)
            eased = t * t * (3 - 2 * t)
            shown = eased if showing else 1.0 - eased  # how much of it is in: 0 gone, 1 all there
            items.append(self._moved_item(item, how, shown, cw, ch, fades))
        return view.model_copy(update={"items": items}), fades

    def _moved_item(self, item, how, shown: float, cw: int, ch: int, fades: dict):
        """One leaf part way through its transition (shown: 0 gone .. 1 all there)."""
        update = {"visible": True}
        fades[item.source] = min(fades.get(item.source, 1.0), 1.0)
        if how.kind == "slide":
            away = 1.0 - shown
            size = getattr(self._sources.get(item.source), "size", None)
            # Just far enough to clear the canvas edge, so it's on screen for the whole slide (the canvas size
            # when the box isn't simple to know).
            bw, bh = item.drawn_size(size) if size and not item.rotation else (0, 0)
            if how.direction == "left":
                update["x"] = item.x - away * (item.x + bw if bw else cw)
            elif how.direction == "right":
                update["x"] = item.x + away * (cw - item.x if bw else cw)
            elif how.direction == "up":
                update["y"] = item.y - away * (item.y + bh if bh else ch)
            else:
                update["y"] = item.y + away * (ch - item.y if bh else ch)
            return item.model_copy(update=update)
        if how.kind == "swipe":
            size = getattr(self._sources.get(item.source), "size", None)
            if size and not item.bounded and not item.rotation:
                left, top, right, bottom = item.crop
                w, h = max(1, size[0] - left - right), max(1, size[1] - top - bottom)
                hide_w, hide_h = min(w - 1, (1.0 - shown) * w), min(h - 1, (1.0 - shown) * h)  # never 0 wide
                if how.direction == "left":  # revealed from the left edge: the right part waits
                    update["crop"] = (left, top, right + int(hide_w), bottom)
                elif how.direction == "right":
                    update["crop"] = (left + int(hide_w), top, right, bottom)
                    update["x"] = item.x + int(hide_w) * item.scale
                elif how.direction == "up":
                    update["crop"] = (left, top, right, bottom + int(hide_h))
                else:
                    update["crop"] = (left, top + int(hide_h), right, bottom)
                    update["y"] = item.y + int(hide_h) * item.sy
                if shown <= 0.0:
                    fades[item.source] = 0.0
                return item.model_copy(update=update)
            # Turned or boxed: a swipe's edge isn't simple there, so it fades instead.
        fades[item.source] = fades[item.source] * shown
        return item.model_copy(update=update)

    def _state_view(self, collection: SceneCollection, layout):
        """A sprig layout as its Live state shows it right now: (layout to draw, per-item fade opacities)."""
        view, fades = self._state_view_only(collection, layout)
        if self._leaf_moves:
            return self._leaf_view(collection, layout, view, fades)
        return view, fades

    def _state_view_only(self, collection: SceneCollection, layout):
        main = collection.main_part(layout)
        fade = self._state_fades.get(main.id)
        if fade is not None:
            start, old_hidden, new_hidden = fade
            t = (time.perf_counter() - start) / STATE_FADE_S
            if t < 1.0:
                t = max(0.0, t)
                fades = {sid: t for sid in old_hidden - new_hidden}  # appearing
                fades.update({sid: 1.0 - t for sid in new_hidden - old_hidden})  # disappearing
                return collection.hide_items(layout, old_hidden & new_hidden), fades
            del self._state_fades[main.id]
        return collection.hide_items(layout, collection.state_hidden(layout)), None

    def _sync_sources(self, compositor) -> None:
        """Create, update and remove source instances so they match the collection."""
        from sprigcast import sprigcore

        sprigcore.sources_named_by = self._collection  # the engine's late-frame line names sources from here
        wanted = {s.id: s for s in self._collection.sources_in_use()}
        for source_id in list(self._sources):
            gone = source_id not in wanted or self._sources[source_id].kind != wanted[source_id].kind
            if gone or source_class(self._sources[source_id].kind) is None:  # its plugin was removed
                if not gone:
                    self._stopped_unknown.add(source_id)
                if _plugin_kind(self._sources[source_id]):
                    log.info(f"plugin {self._sources[source_id].kind} {source_id}: off")  # each its own message
                self._retire(self._sources.pop(source_id))
                self._last_shown.pop(source_id, None)
                self._failing.pop(source_id, None)
                self._failed_said.pop(source_id, None)
                self._camera_wait.pop(source_id, None)
                self._slept_at.pop(source_id, None)
                compositor.forget(source_id)
        shown = None  # worked out once, when an awake source changes
        for source_id, config in wanted.items():
            settings = self._collection.bloom_settings(config)  # a file or colour per bloom, when set
            existing = self._sources.get(source_id)
            if existing is not None and self._needs_new(existing, settings):
                self._retire(self._sources.pop(source_id))  # a new one opens while the old one closes
                existing = None
            if existing is None and source_class(config.kind) is None and source_id in self._stopped_unknown:
                continue  # its plugin was removed: said so once already
            if existing is None:
                try:
                    source = create_source(config.kind, config.id, settings)
                    if hasattr(source, "canvas_fps"):  # captures ask Windows for no more pictures than this
                        source.canvas_fps = drawing_fps(self._collection.canvases)
                    if getattr(source, "wants_engine", False):  # plugins that tap frames or sound (Instant replay)
                        source.engine = self
                    if self._may_sleep(source, fresh=True) and source_id not in self._shown_sources():
                        source.asleep = True  # not on screen: don't even start it until it is
                        source.sleep()
                    else:
                        source.start()
                except Exception as exc:
                    log.warning("source %s (%s) failed to start: %s", config.name, config.kind, exc)
                    if source_class(config.kind) is None:
                        # (Dew, 0.7 build 5 PC: "Source 'Acorn Toss' failed to start: unknown source kind" toasts after
                        # its plugin was removed) its plugin isn't here: it shows nothing, as the Remove prompt said,
                        # and the start-up note names the plugins the garden waits on; no toast, not tried again
                        self._stopped_unknown.add(source_id)
                        continue
                    self.events.put(EngineError(f"Source {config.name!r} failed to start: {exc}"))
                    continue
                if _plugin_kind(source):  # (user 2026-12-25) every plugin in use shows in the log
                    asleep = " (asleep: not on screen)" if getattr(source, "asleep", False) else ""
                    log.info(f"plugin {config.kind} {source_id}: on{asleep}")  # each its own message (Floods)
                self._sources[source_id] = source
            elif existing.settings != settings:
                if not existing.asleep and self._may_sleep(existing):
                    if shown is None:
                        shown = self._shown_sources()
                    if source_id not in shown:
                        # A garden switch hands an id to another garden's leaf (every garden has a browser-1):
                        # updated awake, a Sleep page off screen opened, started the page helper and was put to
                        # sleep the next tick (PC, 0.6 build 5: +150 MB for 90 s on every switch). Asleep first.
                        self._sleep_now(source_id, existing, compositor)
                if _plugin_kind(existing):  # which settings changed, never their values (keys, names)
                    changed = sorted(k for k in {*settings, *existing.settings}
                                     if settings.get(k) != existing.settings.get(k))
                    keys = ", ".join(changed[:8]) + (" ..." if len(changed) > 8 else "")
                    log.info(f"plugin {existing.kind} {source_id}: settings changed ({keys})")  # own message each
                self._safely(source_id, existing, "update", existing.update, settings)
        self._sync_filters(compositor, wanted)
        self._sync_detail()
        compositor.downscale = {c.id: c.downscale for c in self._collection.canvases}
        self._sync_parts(compositor)
        self.mixer.set_sources(list(self._sources.values()))
        names = {c.id: c.name for c in self._collection.sources}
        listen.set_sounds([(sid, names.get(sid, sid)) for sid, s in self._sources.items()
                           if hasattr(s, "read_block") and sid in names])  # what plugins can listen to
        self.mixer.bloom_out = self._quiet_now(self._collection)  # sound per bloom, and sounds of blooms off air
        followed = {  # sounds a Ducking filter listens to
            str(f.settings.get("sound_id")) for s in self._collection.sources for f in s.filters
            if f.kind == "ducking" and f.enabled and f.settings.get("sound_id")}
        for source_id, source in self._sources.items():  # and sources that move with a sound (a PNGtuber)
            follow = getattr(source, "sound_to_follow", None)
            if follow is None:
                continue
            try:
                sound = follow(self._collection)
            except Exception as exc:
                log.warning("source %s couldn't pick a sound to follow: %s", source_id, exc)
                continue
            if sound:
                followed.add(str(sound))
        for gone in set(SOUND_LEVELS) - followed:  # a sound no longer followed mustn't keep its last level
            SOUND_LEVELS.pop(gone, None)
        self.mixer.followed = frozenset(followed)
        self._sync_audio_options()

    def _sync_detail(self) -> None:
        """Tell each sharp source (text, clock cards) the biggest size it's shown at, so it draws that many
        pixels: crisp when it's made big, light when it's small. Only a step change redraws it."""
        sharp = {sid: s for sid, s in self._sources.items() if getattr(s, "sharp", False)}
        shrinks = {sid: s for sid, s in self._sources.items() if getattr(s, "shrinks", False)}
        if not sharp and not shrinks:
            return
        try:
            scales = shown_detail(self._collection, {sid: size_of(s) for sid, s in {**sharp, **shrinks}.items()})
        except Exception as exc:  # never stop the render loop for this: they keep the detail they have
            log.warning("couldn't work out how big sharp sources are shown: %s", exc)
            return
        for source_id, source in shrinks.items():  # videos shown small are decoded small (sources/media.py)
            try:
                step = shrink_step(scales.get(source_id, 1.0))
                if step != getattr(source, "shrink", 1.0):
                    source.set_shrink(step)
            except Exception as exc:  # a plugin's source
                log.warning("source %s set_shrink failed: %s", source_id, exc)
        for source_id, source in sharp.items():
            try:
                step = detail_step(scales.get(source_id, 1.0), size_of(source))
                if step != source.detail:
                    source.set_detail(step)
            except Exception as exc:  # a plugin's source
                log.warning("source %s set_detail failed: %s", source_id, exc)

    def set_sound_out(self, device: str | None) -> None:
        """Play the stream mix on a playback device too (None: stop), e.g. a virtual cable that TikTok LIVE
        Studio uses as its mic, next to SprigCast Camera. Opened only while asked for."""
        current = getattr(self, "_sound_out", None)
        if current is not None and current.device == device:
            return
        if current is not None:
            self.mixer.remove_tap(current.write)
            current.stop()
            self._sound_out = None
        if device:
            out = make_monitor(self.mixer, device)
            out.start()
            self.mixer.add_tap(out.write, ("stream",))
            self._sound_out = out

    @property
    def sound_out_status(self) -> str:
        out = getattr(self, "_sound_out", None)
        return out.status if out is not None else "off"

    def push_key(self, down: bool) -> None:
        """The push-to-talk key went down or up (any thread): the mixer opens or closes the mic per block."""
        self.mixer.push_key(down)

    # Sounds whose "monitor" setting means Stream + me ("monitor" on a display capture is its screen). Android
    # Screen and web pages were left out, so their Stream + me opened no monitor when nothing else was
    # monitored: the meter moved and nothing was heard (PC 2026-11-26).
    MONITORED_KINDS = ("audio_input", "audio_output", "app_audio", "media", "android_screen", "browser")

    def _sync_audio_options(self) -> None:
        """Ducking settings to the mixer; start monitoring when a source is monitored, stop when none is."""
        audio = self._collection.audio
        self.mixer.set_ducking(Ducking(
            enabled=audio.ducking, amount_db=audio.duck_amount_db, threshold_db=audio.duck_threshold_db,
            attack_ms=audio.duck_attack_ms, release_ms=audio.duck_release_ms, hold_ms=audio.duck_hold_ms,
        ))
        self.mixer.set_push(audio.push_mic(self._collection), audio.push_mode, audio.push_release_ms)
        if audio.windows_ducking_off != getattr(self, "_windows_ducking_off", None):
            from sprigcast import sprigcore

            self._windows_ducking_off = audio.windows_ducking_off
            try:
                sprigcore.set_windows_ducking(audio.windows_ducking_off)
            except Exception as exc:  # noqa: BLE001 (an older engine: Windows keeps its own setting)
                log.info("couldn't set Windows ducking: %s", exc)
        device = audio.monitor_device or None
        if device != getattr(self, "_monitor_device", None):  # "Listen through" changed: a monitor on that device
            self._monitor_device = device
            was = self._monitoring
            if was:
                self.mixer.remove_monitor_tap(self.monitor.write)
                self.monitor.stop()
                self._monitoring = False
            self.monitor = make_monitor(self.mixer, device)
        opened = getattr(self, "_sources", {})  # (none yet before the first sync)
        monitoring = any(
            s.settings.get("monitor") and not s.settings.get("muted") for s in self._collection.sources_in_use()
            if s.kind in self.MONITORED_KINDS or hasattr(opened.get(s.id), "read_block")  # and a plugin's own
        )
        if monitoring and not self._monitoring:
            self._monitoring = True
            log.info("monitoring: on, through %s, played by %s", "a chosen device" if device else "the default output",
                     "the engine" if type(self.monitor).__name__ == "EngineMonitor" else "Python")
            self.monitor.start()
            self.mixer.add_monitor_tap(self.monitor.write)
        elif not monitoring and self._monitoring:
            self._monitoring = False
            self.mixer.remove_monitor_tap(self.monitor.write)
            self.monitor.stop()

    def _sync_filters(self, compositor, wanted: dict) -> None:
        """Hand each source's video filters to the compositor and keep its audio filter chain current."""
        from sprigcast.core.filters import freeze_of

        effects = {}
        freezes = {}
        from sprigcast.core.filters import music_filters

        for source_id, source in self._sources.items():
            filters = wanted[source_id].filters
            fx = video_effects(filters)
            if fx.active:
                effects[source_id] = fx
            freeze = freeze_of(filters)
            if freeze is not None:
                freezes[source_id] = (("filter", freeze[0]), freeze[1])
            sound = music_filters(filters, bool((getattr(wanted[source_id], "settings", None) or {}).get("music_mode")))
            chain = getattr(source, "audio_chain", None)
            if chain is not None and (chain.matches(sound) or chain.update(sound)):
                continue
            new_chain = AudioChain(sound)
            source.audio_chain = new_chain if new_chain.processors else None
        filtered = frozenset(effects)  # sources with video filters
        item_freezes = {}
        split, by_canvas = set(), {}
        col = self._collection
        for scene in col.scenes:  # effects on one item only (or one canvas's own filters), under its item key
            for item in scene.items:
                config = wanted.get(item.source)
                own_canvas = config is not None and scene.canvas in config.canvas_filters
                flipped = item.flip_x or item.flip_y  # Place's Flip: drawn as an effect on this item (with_flips)
                if not item.effects and not own_canvas and not flipped:
                    continue
                key = item_key(scene.id, item.source)
                if own_canvas:  # "Same on both canvases" off: this canvas's own list, folded once per canvas
                    split.add(item.source)
                    base = by_canvas.get((item.source, scene.canvas))
                    if base is None:
                        base = by_canvas[(item.source, scene.canvas)] = video_effects(
                            col.filters_for(config, scene.canvas))
                    effects[key] = base  # even with nothing on: not the source's own filters
                else:
                    base = effects.get(item.source) or video_effects(())
                if item.effects:
                    own = video_effects(item.effects)
                    if own.active:
                        effects[key] = with_item(base, own)
                    freeze = freeze_of(item.effects)
                    if freeze is not None:
                        item_freezes[key] = (("filter", freeze[0]), freeze[1])
                if flipped:
                    effects[key] = with_flips(effects.get(key, base), item.flip_x, item.flip_y)
        self._filtered = filtered | split  # (a Move draws such a sprig whole)
        compositor.split_sources = frozenset(split)
        self._base_effects = effects
        self._view_fx_seen = view_fx = self.view_effects
        compositor.effects = {**effects, **view_fx} if view_fx else effects
        self._freeze_filters = freezes
        self._item_freezes = item_freezes

    def _sync_parts(self, compositor) -> None:
        """Tell each nested-part source the size of the layout it shows, and drop textures of layouts that are gone.

        A placement shows the part's layout for the canvas of the scene it sits in.
        """
        collection = self._collection
        placed_on = {}  # source id -> canvas of the first scene that places it
        for scene in collection.scenes:
            for item in scene.items:
                placed_on.setdefault(item.source, scene.canvas)
        for source_id, source in self._sources.items():
            if source.kind != PART_KIND:
                continue
            part = collection.part_of(next(s for s in collection.sources if s.id == source_id))
            canvas = None
            if part is not None:
                shape = collection.shape_for(part, placed_on.get(source_id, part.canvas))
                canvas = next((c for c in collection.canvases if c.id == shape.canvas), None)
            source.part_size = (canvas.width, canvas.height) if canvas else (0, 0)
        alive = {p.id for p in collection.part_scenes()}
        for source in collection.sources:  # placements with their own tweaks render a copy of their own
            part = collection.part_of(source)
            if part is not None and collection.hidden_here(source):
                alive |= {f"{shape.id}~{source.id}" for shape in collection.shapes(part)}
        for key in [k for k in compositor.targets if k.startswith("part:")]:
            if key[5:] not in alive:
                compositor.forget_part(key[5:])

    def _may_sleep(self, source, fresh: bool = False) -> bool:
        if not source.sleeps or self.sleep_policy == "off":
            return False
        if source.kind == "camera" and self.live:
            # Live, a camera stays open once opened: reopened at each switch it held the switch up to 2 s, came up
            # in another format and lined up with the stinger (PC, 2026-11-21). One that is paused (or not opened
            # yet) stays so until its bloom shows: Go Live woke every camera, and the FaceTime light came on with
            # no camera on air (Maple, build 9 Mac, 2026-12-11).
            return fresh or source.asleep
        if self.sleep_policy == "all" or source.kind != "camera":
            return True
        # A camera pauses when its own "Pause when not on screen" is on (the default; it waits CAMERA_SLEEP_AFTER).
        return bool((getattr(source, "settings", None) or {}).get("pause_off_screen", True))

    def _shown_sources(self) -> set[str]:
        """Sources placed in anything drawn right now: on air, fading out, staged, the sprig being edited,
        and every sprig inside those. Hidden items count too, so showing one is instant."""
        collection = self._collection
        stack = self._drawn_scenes(collection)
        if self.editing_part:
            stack += [p for p in collection.part_scenes() if p.id == self.editing_part]
        peek = self.peek
        if peek:  # pointed at in Live: woken (a page loads) before the click, not drawn
            stack += [s for s in collection.scenes if s.id in peek and s not in stack]
        seen = {scene.id for scene in stack}
        shown: set[str] = set()
        while stack:
            scene = stack.pop()
            shown.update(item.source for item in scene.items)
            for inner in collection.inner_shapes(scene):
                if inner.id not in seen:
                    seen.add(inner.id)
                    stack.append(inner)
        return shown

    def _visible_sources(self, skip: frozenset = frozenset()) -> set[str]:
        """Sources actually showing in what's drawn: like _shown_sources, but items with their eye off (or
        hidden by a sprig's Live state or by one placement of it) don't count, nor anything inside them.
        skip: canvases whose blooms are left out (nobody takes their picture: _untaken_canvases)."""
        collection = self._collection
        configs = {s.id: s for s in collection.sources}
        visible: set[str] = set()
        drawn = self._drawn_scenes(collection, skip=skip)
        if self.editing_part:
            drawn += [p for p in collection.part_scenes() if p.id == self.editing_part]
        for scene in drawn:
            _walk_visible(collection, configs, visible, scene, set(), (scene.id,))
        visible.update(sid for (_pid, sid), (_t, showing, _how) in self._leaf_moves.items() if not showing)
        return visible

    def _on_air_visible(self) -> set[str]:
        """Like _visible_sources, for what's on air only (and a bloom fading out): no staged bloom, no sprig being
        edited."""
        collection = self._collection
        configs = {s.id: s for s in collection.sources}
        visible: set[str] = set()
        for canvas in collection.canvases:
            if not canvas.enabled:
                continue
            scenes = [next((s for s in collection.scenes if s.id == collection.active_scenes.get(canvas.id)), None)]
            running = self._transitions.get(canvas.id)
            if running is not None:
                scenes.append(running.outgoing)
            for scene in scenes:
                if scene is not None:
                    _walk_visible(collection, configs, visible, scene, set(), (scene.id,))
        return visible

    def _on_air_blooms(self) -> set[str]:
        """The blooms on air on the canvases that are on (a twin as the bloom it's linked to, as Plays In keeps them),
        and one a transition is leaving."""
        collection = self._collection
        ids = {collection.active_scenes.get(c.id) for c in collection.canvases if c.enabled}
        ids |= {t.outgoing.id for t in self._transitions.values() if getattr(t, "outgoing", None) is not None}
        return {collection.bloom_key(i) for i in ids if i}

    def _show_hidden(self, visible: set[str] | None = None) -> None:
        """Tell each awake source when its eye goes off or on (a video pauses, then starts over or carries on)."""
        if visible is None:  # worked out by _rest_sources this tick, else now
            visible = self._visible if self._visible_fresh else self._visible_sources()
        self._visible_fresh = False
        told = self._told_hidden
        on_air = placed = air_blooms = None  # worked out only if a sound file is about (below)
        for source_id, source in self._sources.items():
            if source.asleep:
                told.pop(source_id, None)  # said again once it wakes
                continue
            hidden = source_id not in visible
            if getattr(source, "follows_air", False):
                # A sound file placed in a bloom plays while that bloom is on air, like a video (an OBS import's
                # Starting Soon music never played, PC 2026-11-20); a staged bloom in Build stays quiet. One only
                # in the Sound list isn't told at all: it plays when you press play.
                if placed is None:
                    on_air, placed = self._on_air_visible(), {i.source for sc in self._collection.scenes
                                                              for i in sc.items}
                # (user 2026-12-19 "auto play on specific blooms", Starting Soon music pressed by hand) one with
                # blooms picked (its Plays In, the same picks that keep it quiet elsewhere) plays while one of them is
                # on air, placed or not
                config = next((c for c in self._collection.sources if c.id == source_id), None)
                picks = set(self._collection.sound_blooms(config)) if config is not None else set()
                if not picks and source_id not in placed:
                    continue
                if picks and air_blooms is None:
                    air_blooms = self._on_air_blooms()
                hidden = not (picks & air_blooms) if picks else source_id not in on_air  # picked: those decide
            if told.get(source_id) != hidden:
                told[source_id] = hidden
                tell = getattr(source, "set_hidden", None)
                began = time.perf_counter()
                try:
                    if tell is not None:
                        tell(hidden)
                except Exception as exc:  # a plugin's source: never stop the render loop for it
                    log.warning("source %s set_hidden failed: %s", source_id, exc)
                # The late-frame line names the slowest: "telling sources shown or hidden" took 1146 ms on the PC
                # (2026-11-21) with nothing saying which source.
                spent = time.perf_counter() - began
                if spent > getattr(self, "_slowest_rest", ("", "", 0.0))[2]:
                    self._slowest_rest = (source_id, "hidden" if hidden else "shown", spent)
        for source_id in [s for s in told if s not in self._sources]:
            del told[source_id]

    def _untaken_canvases(self) -> frozenset[str]:
        """Enabled canvases nobody takes a picture of right now (see UNTAKEN_SLEEP_AFTER): no preview or projector
        showing them (self.previews, "next:<id>" for Build's staged bloom), no frame tap (recordings, streams,
        Source record's "clean:<id>", Instant replay; a view's tap counts for the canvas it rides on). Empty while
        previews aren't told (None: everything counts as shown), a picture is being grabbed or a bloom is
        pointed at, and with the off switch."""
        previews = self.previews
        if previews is None or self._grabs or self.peek or os.environ.get("SPRIGCAST_NO_SLEEP_UNTAKEN", "0") not in (
                "", "0"):
            return frozenset()
        with self._taps_lock:
            tapped = [key for key, callbacks in self._taps.items() if callbacks]
        taken: set[str] = set(self.pictured)
        for key in (*previews, *tapped):
            if key.startswith("view:"):
                view = self.views.get(key[5:])
                if view is not None:
                    taken.add(view[0])
            else:
                taken.add(key.split(":", 1)[1] if ":" in key else key)
        return frozenset(c.id for c in self._collection.canvases if c.enabled and c.id not in taken)

    def _rest_sources(self, compositor, now: float) -> None:
        """Put sources nothing has shown for a while to sleep, and wake the ones that are shown again.

        A sleeping capture or camera stops and frees its frames, a clock stops redrawing, and every
        sleeper's texture is dropped, so scenes you aren't using cost neither memory nor CPU. The
        short wait keeps flicking between two scenes from stopping and starting things each time.
        """
        shown = self._shown_sources()
        visible = self._visible = self._visible_sources()
        self._visible_fresh = True
        untaken = self._untaken_canvases()
        if untaken != self._untaken_said:
            if untaken:
                log.info("nothing shows or sends the %s canvas%s; %s sources rest after %.0f s (cameras keep their "
                         "own wait)", " and ".join(sorted(untaken)), "es" if len(untaken) > 1 else "",
                         "their" if len(untaken) > 1 else "its", UNTAKEN_SLEEP_AFTER)
            else:
                log.info("every canvas is shown or sent again; their sources are awake")
            self._untaken_said = untaken
        # Shown only on canvases nobody takes: rest like an eye-off leaf, after UNTAKEN_SLEEP_AFTER.
        taken_visible = self._visible_sources(skip=untaken) if untaken else visible
        unseen = visible - taken_visible
        slowest = ("", "", 0.0)  # (source, wake or sleep, seconds): named in the late-frame line
        self._woke = 0
        waking_spent = 0.0
        for source_id, source in self._sources.items():
            began = time.perf_counter()
            if (source_id in visible and source_id not in unseen) or not self._may_sleep(source):
                self._last_shown[source_id] = now
                if source.asleep:
                    # A bloom's sources woken all in one tick held that frame 17-58 ms, on every canvas (PC soak
                    # 2026-11-19: a vertical-only switch made the streamed horizontal canvas late). Once this
                    # tick's waking has taken WAKE_BUDGET_S, the rest stay asleep one more tick (a switch that
                    # waits for their pictures waits for these too: _wait_for_waking).
                    if waking_spent >= WAKE_BUDGET_S:
                        continue
                    source.asleep = False
                    if source.kind == "camera":
                        self._camera_back(source_id, now)
                    self._failing.pop(source_id, None)  # asked for a picture straight away
                    if self._native is not None:
                        self._native.shown_again(source_id)  # the picture it had (_sleep_now), before any new one
                    self._safely(source_id, source, "wake", source.wake)
                    self._woke += 1
                    waking_spent += time.perf_counter() - began
            elif not source.asleep and now - self._last_shown.setdefault(source_id, now) >= (
                    self._camera_wait.get(source_id, CAMERA_SLEEP_AFTER) if source.kind == "camera"
                    else UNTAKEN_SLEEP_AFTER if source_id in unseen
                    else 0.0 if getattr(source, "eye_off_sleeps_now", False)
                    else SLEEP_AFTER if source_id in shown else 0.0):
                self._sleep_now(source_id, source, compositor, now)
            else:
                continue
            spent = time.perf_counter() - began
            if spent > slowest[2]:
                slowest = (source_id, "sleep" if source.asleep else "wake", spent)
        self._slowest_rest = slowest

    def _sleep_now(self, source_id: str, source, compositor, now: float | None = None) -> None:
        source.asleep = True
        if source.kind == "camera":
            self._slept_at[source_id] = time.perf_counter() if now is None else now
        self._safely(source_id, source, "sleep", source.sleep)
        native = self._native
        if native is not None and os.environ.get("SPRIGCAST_KEEP_ASLEEP_PICTURES") == "1":
            native = None
        if getattr(source, "keeps_picture", False):
            if native is not None:
                native.rest(source_id)
        else:
            if source_id in getattr(compositor, "textures", {}):
                self._had_picture.add(source_id)
            else:
                self._had_picture.discard(source_id)
            compositor.forget(source_id)
            if native is not None:
                native.forget_asleep(source_id)

    # Lifecycle safety ---------------------------------------------------------------------------------

    @staticmethod
    def _needs_new(source, settings: dict) -> bool:
        """True when a settings change means closing this source and opening a new one (Source.needs_new)."""
        try:
            return bool(source.needs_new(settings))
        except Exception as exc:  # a plugin's source: update it in place as before
            log.warning("source %s needs_new failed: %s", getattr(source, "id", "?"), exc)
            return False

    def _retire(self, source) -> None:
        """Close a source that's gone. Its stop() may wait for a device or a thread, so it runs on the closing
        helper (core/retire.py), never here: the render thread doesn't wait for anything."""
        if getattr(source, "stop_may_wait", True):
            retire.RETIRER.retire(source)
        else:
            self._safely(getattr(source, "id", "?"), source, "stop", source.stop)

    def _safely(self, source_id: str, source, step: str, call, *args) -> bool:
        """call(*args) for one source; if it fails, say so for that source and carry on with the rest."""
        try:
            call(*args)
            return True
        except Exception as exc:
            self._source_failed(source_id, source, step, exc)
            return False

    def _source_failed(self, source_id: str, source, step: str, exc: Exception) -> None:
        problem = f"{type(exc).__name__}: {exc}"
        if self._failed_said.get(source_id) != (step, problem):  # each new problem once, not every frame
            self._failed_said[source_id] = (step, problem)
            log.error("source %s (%s) failed in %s: %s", source_id, getattr(source, "kind", "?"), step, problem,
                      exc_info=exc)
            name = next((c.name for c in self._collection.sources if c.id == source_id), source_id)
            self.events.put(EngineError(f"Source {name!r} has a problem: {problem}"))
        try:
            source.status = f"failed: {problem}"[:160]
        except Exception:  # noqa: BLE001 (a read-only status: the log has it)
            pass

    def _source_works_again(self, source_id: str, source) -> None:
        self._failing.pop(source_id, None)
        said = self._failed_said.pop(source_id, None)
        if said is not None:
            log.info("source %s (%s) works again", source_id, getattr(source, "kind", "?"))
        if str(getattr(source, "status", "")).startswith("failed:"):
            try:
                source.status = "ok"
            except Exception:  # noqa: BLE001
                pass

    def _camera_back(self, source_id: str, now: float) -> None:
        """A closed camera is on screen again: back soon, it stays open longer next time; else 30 s again."""
        slept = self._slept_at.pop(source_id, None)
        if slept is None or now - slept > CAMERA_BACK_SOON_S:
            self._camera_wait.pop(source_id, None)
            return
        wait = min(CAMERA_SLEEP_MAX, 2 * self._camera_wait.get(source_id, CAMERA_SLEEP_AFTER))
        if wait != self._camera_wait.get(source_id):
            log.info("camera %s needed again %.0f s after it closed: now stays open %.0f s off screen",
                     source_id, now - slept, wait)
        self._camera_wait[source_id] = wait

    def _drawn_scenes(self, collection: SceneCollection, held_back: frozenset = frozenset(),
                      skip: frozenset = frozenset()) -> list:
        """Scenes drawn right now. held_back: canvases whose bloom switched to is left out, for its sprigs: the
        canvas still shows the old one (_wait_for_waking) this tick. Its sources wake, but its sprigs are drawn
        from the tick it shows, not on every tick it waits (both blooms' sprigs each held tick: "sprigs 51.9 ms"
        on the PC, 2026-11-18)."""
        drawn = []
        for canvas in collection.canvases:
            if not canvas.enabled or canvas.id in skip:
                continue
            on_air = collection.active_scenes.get(canvas.id)
            for scene_id in (on_air, self.staged.get(canvas.id)):
                if scene_id == on_air and canvas.id in held_back:
                    continue
                scene = next((s for s in collection.scenes if s.id == scene_id), None)
                if scene is not None and scene not in drawn:
                    drawn.append(scene)
            running = self._transitions.get(canvas.id)
            if running is not None and running.outgoing not in drawn:
                drawn.append(running.outgoing)
            waiting = self._waking.get(canvas.id)
            if waiting is not None and waiting[0] not in drawn:  # still on screen while a camera opens
                drawn.append(waiting[0])
        for name in list(self.views):  # what the virtual camera shows wakes its sources (and sprigs)
            _canvas, scene = self._view_scene(name)
            if scene is not None and scene not in drawn:
                drawn.append(scene)
        return drawn

    # Move transition -----------------------------------------------------------------------------------

    def _move_pieces(self, scene, sizes: dict, hidden: frozenset = frozenset(), keep: frozenset = frozenset()) -> list:
        """A bloom as the pieces a Move transition moves (render/move.py flatten): sprigs that fill the
        canvas one to one are opened up so what's inside them moves on its own."""
        collection = self._collection
        canvases = {c.id: (c.width, c.height) for c in collection.canvases}
        sources = {s.id: s for s in collection.sources}

        def part_size(source_id: str, canvas_id: str):
            source = sources.get(source_id)
            part = collection.part_of(source) if source is not None else None
            return canvases.get(collection.shape_for(part, canvas_id).canvas) if part is not None else None

        def view(shape, source):
            layout, fades = self._state_view(collection, shape)
            if collection.hidden_here(source):
                layout = collection.placement_view(source, layout)
            return layout, fades

        filtered, frozen = self._filtered, self._frozen  # a frozen sprig is drawn whole too: its held picture
        return move.flatten(scene, collection, sizes, part_size, view,
                            lambda sid: sid not in filtered and sid not in frozen,
                            canvases.get(scene.canvas, (0, 0)), hidden, keep)

    def _move_both(self, outgoing, incoming, sizes: dict, hidden: frozenset = frozenset()) -> tuple[list, list]:
        """Both blooms of a Move as pieces (render/move.py both): a sprig drawn whole in one is drawn whole in the
        other, so the two pair up and it glides."""
        def lay_out(keep: frozenset) -> tuple[list, list]:
            old = self._move_pieces(outgoing, sizes, hidden, keep)
            return old, (self._move_pieces(incoming, sizes, hidden, keep) if incoming is not None else [])

        return move.both(lay_out)

    def _move_layout(self, running: Running, canvas, hidden: frozenset = frozenset()) -> tuple[list, list]:
        """A Move's two blooms on a canvas as pieces (render/move.py flatten): the one it leaves, the one it goes
        to. The native engine takes them once, when the Move starts, and works out every frame itself."""
        sizes = {source_id: size_of(source) for source_id, source in self._sources.items()}
        return self._move_both(running.outgoing, self._collection.active_scene(canvas.id), sizes, hidden)

    def _move_frame(self, running: Running, canvas, progress: float, hidden: frozenset = frozenset()) -> list:
        """This frame of a Move transition on a canvas, as pieces to draw (see compositor.render)."""
        old, now = self._move_layout(running, canvas, hidden)
        t = running.settings
        return move.frame(old, now, progress, t.easing, t.unmatched, (canvas.width, canvas.height))

    def _move_light(self, collection: SceneCollection, drawn: list) -> list:
        """What to draw sprigs for: during a Move, the bloom it moves out of needs only the sprigs it draws
        whole, not the ones opened up into their pieces (their sources are drawn straight onto the canvas)."""
        outgoing = {id(r.outgoing): cid for cid, r in self._transitions.items()
                    if r.settings.kind == "move" and r.began is not None}
        if not outgoing:
            return drawn
        held = {id(w[0]) for w in self._waking.values()}  # shown as it is while a camera opens
        out = []
        for scene in drawn:
            if id(scene) not in outgoing or id(scene) in held:
                out.append(scene)
                continue
            whole: dict[str, list] = {}  # canvas id -> sprigs drawn whole
            for piece in self._move_both(scene, collection.active_scene(outgoing[id(scene)]), {})[0]:
                if collection.part_of(collection.source(piece.source)) is not None:
                    whole.setdefault(piece.canvas, []).append(SceneItem(source=piece.source))
            for canvas_id, items in whole.items():  # stand-ins placing just those sprigs, so they are drawn
                out.append(Scene(id=f"~move:{scene.id}", name="", canvas=canvas_id, items=items))
        return out

    def _render_parts(self, compositor, sizes: dict[str, tuple[int, int]], now: float) -> None:
        """Render every part layout in use once (inner ones first), then point each placement at its texture."""
        collection = self._collection
        # Only layouts that something drawn this tick shows, however deep: what is on air, the scene a
        # transition fades out of, the bloom being edited in Build, and the Part editor. The other blooms'
        # sprigs cost nothing until they are switched to.
        used: set[str] = set()
        held = self._sprigs_held = frozenset(cid for cid in self._waking if self._switch_waits(compositor, cid, now))
        stack = self._move_light(collection, self._drawn_scenes(collection, held))
        editing = None if self._engine_edits else self.editing_part  # the engine shows the open sprig itself
        if editing:
            stack += [p for p in collection.part_scenes() if p.id == editing]
            used.add(editing)
        while stack:
            for inner in collection.inner_shapes(stack.pop()):
                if inner.id not in used:
                    used.add(inner.id)
                    stack.append(inner)
        textures = {}
        plan = self._sprig_plan(collection)
        for part, size, tweaks in plan.order:
            if part.id not in used:
                continue
            compositor.parts = self._part_sources(textures, compositor)
            if part.id == editing:
                view, fades = part, None  # being edited: show every item, whatever its Live state
            else:
                view, fades = self._sprig_view(plan, collection, part)
            textures[part.id] = compositor.render_part(part.id, size, view, sizes, fades)
            if part.id == editing and self._preview_due("part", now):
                self.readbacks += 1
                data, drawn = self._read_full(compositor, f"part:{part.id}", now)
                if data is not None:
                    self.part_frames.put(Frame(f"part:{part.id}", size[0], size[1], data, drawn))
            # Placements of this layout with their own tweaks (hidden items) get their own copy.
            for source in tweaks:
                key = (source.id, part.id)
                tweaked = plan.tweaked.get(key) if fades is None and view is plan.views.get(part.id) else None
                if tweaked is None:
                    tweaked = collection.placement_view(source, view)
                    if fades is None and view is plan.views.get(part.id):
                        plan.tweaked[key] = tweaked
                textures[key] = compositor.render_part(f"{part.id}~{source.id}", size, tweaked, sizes, fades)
        compositor.parts = self._part_sources(textures, compositor)
        self._part_textures, self._parts_used = textures, used  # for screenshots (see _render_shot)

    def _render_staged(self, compositor, canvas, sizes, now: float) -> None:
        """Build: draw the bloom being edited on this canvas, for its preview only (not for outputs)."""
        scene_id = self.staged.get(canvas.id)
        if scene_id is None or scene_id == self._collection.active_scenes.get(canvas.id):
            return
        if not self._preview_due(f"next:{canvas.id}", now):
            return
        scene = next((s for s in self._collection.scenes if s.id == scene_id), None)
        if scene is None:
            return
        target = canvas.model_copy(update={"id": f"next:{canvas.id}"})
        compositor.render(target, scene, sizes)
        mailbox = self.frames.setdefault(target.id, Mailbox())
        frame = self._preview_frame(compositor, target.id, (canvas.width, canvas.height), now)
        if frame is not None:
            mailbox.put(frame)

    def _render_clean(self, compositor, canvas, sizes, now: float, outputs, native=None) -> None:
        """Source record: draw the bloom on air without the left-out sources, for taps on "clean:<id>".

        Only items placed in the bloom itself are left out (a whole sprig can be); it cuts between blooms
        instead of running the transition."""
        hidden = self.clean_hidden.get(canvas.id)
        if hidden is None or not outputs:
            self._clean_scenes.pop(canvas.id, None)
            return
        key = self._engine_cleans(native, canvas.id, outputs)
        if key is not None:  # the engine draws it in a slot of its own and hands its frames on
            native.set_outputs(key, self._output_keys(native, outputs), canvas.downscale)
            self._native_outputs(native, SimpleNamespace(id=key), outputs)
            return
        target = canvas.model_copy(update={"id": f"clean:{canvas.id}"})
        scene = self._collection.active_scene(canvas.id)
        compositor.render(target, self._collection.hide_items(scene, set(hidden)) if scene else scene, sizes)
        frames: dict = {}
        for callback, nv12_size in outputs:
            frame = self._output_frame(compositor, target, callback, nv12_size, now, frames)
            if frame is None:
                continue
            try:
                callback(frame)
            except Exception:
                log.exception("frame tap for %s failed", target.id)

    def _stand_by_tick(self, source_id: str, source, native, compositor) -> None:
        """Stand By: the card shows in this leaf's box (sent once per size), and its own pictures are dropped. The
        camera stays open: the engine's player is let go of (it plays on, unseen) and comes back at once after."""
        if native is not None:
            native.attach_media(source_id, None)
        try:
            if getattr(source, "engine_player", None) is not None:
                source.engine_tick()  # its own housekeeping (a phone's turn hold, a lost camera said)
            else:
                source.video_frame()  # Python reads it: taken and dropped, so none wait
        except Exception as exc:  # noqa: BLE001 - this source's problem only
            self._source_failed(source_id, source, "video_frame", exc)
        box = size_of(source)
        try:
            frame = self._stand_by.frame(source_id, source.settings, box)
        except Exception:  # noqa: BLE001 - the card couldn't be painted: its own picture shows as before
            log.exception("the Stand By card for %s couldn't be painted", source_id)
            self._stand_by.drop(source_id)
            return
        if frame is None:
            return
        log.info("%s: Stand By card shown (%d x %d)", source_id, frame.shape[1], frame.shape[0])
        if native is not None and not self._python_drew:
            self._held_back[source_id] = (frame, "BGRA", box)
        else:
            self._held_back.pop(source_id, None)
            self._upload(compositor, source_id, frame, "BGRA", box)
        if native is not None:
            native.upload(source_id, frame, "BGRA", box)

    def _upload_held(self, compositor, held_back: dict) -> None:
        """Pictures held back for Python's compositor, now that it draws again. One that fails to copy is let go
        (said once for all of them), never tried again: the native simple run (2026-11-18) had a held-back
        Local time picture fail every tick, restart the graphics once a minute for 5 minutes, and keep
        the stream at 0 frames, because the same picture was kept and copied again after every restart."""
        failed = []
        for source_id, (frame, order, layout) in held_back.items():
            source = self._sources.get(source_id)
            if source is None or getattr(source, "asleep", False):
                continue  # gone, or asleep: it sends a fresh picture when it wakes
            try:
                self._upload(compositor, source_id, frame, order, layout, held=True)
            except Exception:  # noqa: BLE001 - _upload said which and why
                failed.append(source_id)
        if failed:
            log.warning("let go of held-back pictures that failed to copy: %s (their next pictures are copied as "
                        "usual)", ", ".join(failed))

    def _upload(self, compositor, source_id: str, frame, order: str, layout, held: bool = False) -> None:
        """compositor.upload, saying which source's picture it was if the copy fails. The PC heavy run
        (2026-11-17) had an access violation inside the copy to the card, twice, with nothing to say whose."""
        if isinstance(frame, drawn.Drawn):  # a list of pictures (core/drawn.py): Python's compositor gets it painted
            frame, order = frame.picture(), painted.Frame.channel_order
        try:
            compositor.upload(source_id, frame, order, layout)
        except Exception:
            source = self._sources.get(source_id)
            base = getattr(frame, "base", None)
            log.error("the picture of %s (%s%s) failed to copy to the graphics card: %s %s, strides %s, "
                      "%s, owned by %s", source_id, getattr(source, "kind", "?"), ", held back" if held else "",
                      getattr(frame, "shape", "?"), getattr(frame, "dtype", "?"), getattr(frame, "strides", "?"),
                      "contiguous" if getattr(getattr(frame, "flags", None), "c_contiguous", False)
                      else "not contiguous", type(base).__name__ if base is not None else "itself")
            raise

    def native_shot(self, canvas_id: str) -> tuple[bytes, int, int] | None:
        """A screenshot of a canvas the native engine draws, read from the engine (any thread; waits for its
        next frames): (BGRA premultiplied, width, height). None when Python must draw it: no engine, a canvas
        it doesn't show, or sources that stay out of screenshots. Before, every Control API screenshot on the
        native engine woke Python's compositor to draw the whole canvas on its own (PC heavy run, 2026-11-17:
        573-602 ms held each minute, twice followed by the graphics restarting)."""
        native = self._native
        if native is None or native.failed or not native.draws(canvas_id):
            return None
        try:
            hidden = self._not_in_screenshots()
            if canvas_id.startswith("view:"):  # a shot view (set_view shot=True), drawn in a slot of its own
                if canvas_id[5:] not in self._engine_views or hidden:
                    return None
            elif hidden and hidden & self._on_air_sources(self._collection, canvas_id):
                return self._native_clean_shot(canvas_id, hidden)  # Snap's polaroid is up in this canvas
            slot = native._slots.get(canvas_id)
            size = native.engine._sizes.get(slot) if slot is not None else None
            if size is None:
                return None
            return native.engine.read_bgra(slot), size[0], size[1]
        except Exception as exc:  # noqa: BLE001 (the engine stopped, or the canvas changed: Python draws it)
            log.info("screenshot of %s from the native engine failed (%s): drawn here instead", canvas_id, exc)
            return None

    def _native_clean_shot(self, canvas_id: str, hidden: frozenset[str]) -> tuple[bytes, int, int] | None:
        """A screenshot of a canvas without the sources that stay out of screenshots (Snap's polaroid), drawn by the
        native engine in a view of its own, however deep in sprigs they sit (native_bridge.snapshot_draws, without).
        Mid-transition it is the bloom being switched to. None: Python draws it (_render_shot), as with
        SPRIGCAST_NO_NATIVE_SHOTS=1."""
        if os.environ.get("SPRIGCAST_NO_NATIVE_SHOTS") or self._collection.active_scene(canvas_id) is None:
            return None
        return self.native_picture(f"~shot-clean:{canvas_id}", canvas_id, "clean", frozenset(hidden))

    def native_picture(self, name: str, canvas_id: str, kind: str, ref) -> tuple[bytes, int, int] | None:
        """One picture of a view (SHOT_KINDS) drawn by the native engine in a slot of its own, for as long as it
        takes: set, waited for (NATIVE_PICTURE_WAIT_S), read, let go. (BGRA premultiplied, width, height), or None
        when the engine doesn't take it (Python draws it instead). Any thread but the render thread: it waits."""
        from sprigcast.render.native_bridge import view_key

        native = self._native
        if native is None or native.failed or threading.current_thread() is self._thread:
            return None
        look = ref[3] if kind == "grab" else None
        look_key = item_key(f"view:{name}", ref[0]) if look is not None else ""
        if look is not None:
            self._set_picture_look(look_key, look)  # before the view: it is never drawn without its look
        self.set_view(name, canvas_id, kind, ref, shot=True)
        try:
            until = time.monotonic() + NATIVE_PICTURE_WAIT_S
            while not self.native_view_ready(name):
                if self.native_view_ready(name) is None or time.monotonic() > until:
                    return None
                time.sleep(0.01)
            slot = native._slots.get(view_key(name))
            size = native.engine._sizes.get(slot) if slot is not None else None
            if size is None:
                return None
            return native.engine.read_bgra(slot), size[0], size[1]
        except Exception as exc:  # noqa: BLE001 (the engine stopped or the view changed: Python draws it)
            log.info("a picture of %s from the native engine failed (%s): drawn here instead", name, exc)
            return None
        finally:
            self.set_view(name, None)
            if look is not None:
                self._set_picture_look(look_key, None)

    def _left_out_deep(self) -> dict:
        """What the views being pictured now leave out inside sprigs too (native.sync's `without`), if any."""
        views = self.views
        without = {name: views[name][2] for name in self._shot_views
                   if name in self._engine_views and name in views and views[name][1] == "clean"}
        return {"without": without} if without else {}

    def _not_in_screenshots(self) -> frozenset[str]:
        """Sources that are only for show on stream and stay out of screenshots (Snap: its polaroid is the
        screenshot being shown off; a screenshot taken while one is up shouldn't have it in)."""
        return frozenset(source_id for source_id, source in self._sources.items()
                         if not getattr(source, "in_screenshots", True))

    def _render_shot(self, compositor, canvas, held, extra: dict, sizes, now: float, outputs, hidden) -> bool:
        """For taps on "shot:<canvas id>" (screenshots): the canvas as on air, with the hidden sources left out
        however deep in sprigs they sit. Sprigs that hold one are drawn again without it (only for this
        frame, into their own textures); everything else reuses this tick's textures. False if it couldn't
        (the screenshot then gets the canvas as it is)."""
        collection = self._collection
        parts_before = compositor.parts
        try:
            textures = dict(self._part_textures)
            used = self._parts_used
            changed: set[str] = set()
            if used:
                for part in collection.part_order():
                    if part.id not in used:
                        continue
                    if not (any(item.source in hidden for item in part.items)
                            or any(inner.id in changed for inner in collection.inner_shapes(part))):
                        continue
                    canvas_of = next((c for c in collection.canvases if c.id == part.canvas), None)
                    if canvas_of is None:
                        continue
                    changed.add(part.id)
                    compositor.parts = self._part_sources(textures, compositor)
                    size = (canvas_of.width, canvas_of.height)
                    if part.id == self.editing_part:
                        view, fades = part, None
                    else:
                        view, fades = self._state_view(collection, part)
                    view = collection.hide_items(view, set(hidden))
                    textures[part.id] = compositor.render_part(f"shot~{part.id}", size, view, sizes, fades)
                    main = collection.main_part(part)
                    for source in collection.sources:
                        if collection.part_of(source) is main and collection.hidden_here(source):
                            tweaked = collection.hide_items(collection.placement_view(source, view), set(hidden))
                            textures[(source.id, part.id)] = compositor.render_part(
                                f"shot~{part.id}~{source.id}", size, tweaked, sizes, fades)
            compositor.parts = self._part_sources(textures, compositor)
            target = canvas.model_copy(update={"id": f"shot:{canvas.id}"})
            scene = held or collection.active_scene(canvas.id)
            more = dict(extra)
            if more.get("previous") is not None:
                more["previous"] = collection.hide_items(more["previous"], set(hidden))
            if more.get("move") is not None:  # a Move: its pieces without them, however deep
                more["move"] = partial(more["move"], hidden=frozenset(hidden))
            compositor.render(target, collection.hide_items(scene, set(hidden)) if scene else scene, sizes, **more)
            frame = Frame(target.id, canvas.width, canvas.height, compositor.read(target.id), now)  # now, not later
        except Exception:
            log.exception("drawing a screenshot without %s failed", sorted(hidden))
            return False
        finally:
            compositor.parts = parts_before
        for callback, _nv12 in outputs:
            try:
                callback(frame)
            except Exception:
                log.exception("frame tap for %s failed", target.id)
        return True

    def _tap_due(self, callback, canvas_fps: int, now: float) -> bool:
        """Whether a tap capped below the canvas's rate (tap_fps) takes this frame. The Mac's virtual camera runs
        at 30 fps, yet each 60 fps frame was read back for it at 1080p: 13-29 ms a frame on a 2018 MacBook Pro's
        UHD 630, 1605 frames not drawn in time and "Struggling" at 8% CPU (Mac build 32, rows 192 and 198)."""
        cap = _tap_fps(callback)
        if not cap or canvas_fps <= cap:
            return True
        last = self._tap_last.get(id(callback), -1.0)
        if now - last < 1.0 / cap - 0.25 / canvas_fps:  # a quarter frame early still counts: ticks jitter
            return False
        self._tap_last[id(callback)] = now
        return True

    def _output_frame(self, compositor, canvas, callback, nv12_size, now: float, made: dict):
        """_frame for one output. An encoder that takes frames on the card (SprigCast's NVENC, see
        render/gpu_share.py) gets a GpuFrame instead, with no read-back; when none can be made this tick it gets
        the read-back frame as before. Outputs of one size share one of each."""
        if nv12_size is not None and getattr(self, "_native", None) is None and _wants_gpu(callback):
            key = ("gpu", nv12_size)
            if key not in made:
                share = getattr(compositor, "share_nv12", None)
                made[key] = share(canvas.id, nv12_size, now) if share is not None else None
            if made[key] is not None:
                return made[key]
        return self._frame(compositor, canvas, nv12_size, now, made)

    def _frame(self, compositor, canvas, nv12_size, now: float, made: dict) -> Frame | None:
        """This canvas for an output (NV12 at its size) or a full-size preview (RGBA). None: nothing yet.

        With wait_free, NV12 comes back a tick late without the CPU waiting on the GPU (see compositor._Pbos).
        """
        if nv12_size in made:
            return made[nv12_size]
        self.readbacks += 1
        if nv12_size is None:
            data, drawn = self._read_full(compositor, canvas.id, now)
            frame = None if data is None else Frame(canvas.id, canvas.width, canvas.height, data, drawn)
        elif self.wait_free:
            data, drawn = compositor.read_nv12_later(canvas.id, nv12_size, now, now)
            frame = None if data is None else Frame(canvas.id, nv12_size[0], nv12_size[1], data, drawn, "nv12")
        else:
            data = compositor.read_nv12(canvas.id, nv12_size)
            frame = Frame(canvas.id, nv12_size[0], nv12_size[1], data, now, "nv12")
        made[nv12_size] = frame
        return frame

    def _read_full(self, compositor, target_id: str, now: float) -> tuple[bytes | None, float]:
        """A whole canvas as RGBA: with wait_free a tick late without waiting on the GPU (it waited 100-140 ms
        about ten times an hour on the PC, 2026-11-16), else now. (None, 0) while nothing is ready yet."""
        later = getattr(compositor, "read_full_later", None) if self.wait_free else None
        if later is None:  # waiting reads, or a compositor without it
            return compositor.read(target_id), now
        data, drawn = later(target_id, now, now)
        return data, (drawn if data is not None else 0.0)

    @staticmethod
    def _output_keys(native, outputs) -> list:
        """Each frame tap as the native engine names its output (native_bridge output_key): its NV12 size and
        whether its encoder takes frames on the card. None for a full-size RGBA tap.

        A recording or stream that can take its frames from the engine itself (link_writer) gets an output of
        its own while the engine has outputs to spare: two of them sharing one output meant only one could be
        handed its frames (on the card, or at all), and the other took them through Python and lost some
        (horizontal.mkv at 57.17 fps beside the stream's encoder on the PC, 2026-11-18). Each extra output is
        one more scale on the graphics card, nothing on the CPU."""
        plain = [(native.output_key(size, size is not None and _wants_gpu(callback)), callback)
                 for callback, size in outputs]
        own = [native.output_key(size, size is not None and _wants_gpu(callback), id(callback.__self__))
               if key is not None and _engine_writer(callback) else key
               for (key, callback), (_cb, size) in zip(plain, outputs)]
        if len(set(own)) <= _engine_outputs(native):
            return own
        return [key for key, _callback in plain]  # too many: alike ones share, as before

    def _native_outputs(self, native, canvas, outputs) -> None:
        """Hand each output every frame the native engine finished for it, oldest first, each with the time
        the engine drew it: NV12 bytes, or the frame on the card for an encoder that takes it there (outputs
        alike share the frames). A recording through the engine's own writer is linked instead: the engine hands
        its frames over itself (native_bridge link_taps)."""
        made: dict = {}
        lost: dict = {}
        keys = self._output_keys(native, outputs)
        link_taps = getattr(native, "link_taps", None)
        # Recordings the engine hands frames to itself (its own writer): nothing for them here.
        linked = link_taps(canvas.id, [(callback, key) for (callback, _size), key in zip(outputs, keys)]) \
            if link_taps is not None else set()
        for (callback, _size), key in zip(outputs, keys):
            if id(getattr(callback, "__self__", None)) in linked:
                continue
            every = getattr(callback, "every_s", 0.0)  # a picture for the window only: a few a second will do
            if every:
                # Taken when one is due and no oftener, like a preview: the ticks between rest. Its frames used
                # to pass through here 60 times a second, which kept every tick working: with the Filters window
                # open the previews fell to 17-24 a second for as long as it stayed open (the user's stream,
                # 2026-11-27: "sources 22.5, sprigs 15.8" ms a tick, about 200 late in every 10 s).
                due = self._lazy_due.get(callback, 0.0)
                if self._tick_now + 0.25 * self._interval < due:
                    self._next_preview = min(self._next_preview, due)
                    continue
                self._lazy_due[callback] = due = self._tick_now + every
                self._next_preview = min(self._next_preview, due)
                # As a Frame, like the ones below: the engine's own are (bytes, time) pairs, and the Filters
                # window's taker failed on one ("'tuple' object has no attribute 'data'", a tester's PC, 2026-11-28).
                frames = made[key] if key in made else [
                    frame if key[1] or isinstance(frame, Frame)
                    else Frame(canvas.id, key[0][0], key[0][1], frame[0], frame[1], "nv12")
                    for frame in native.take_outputs(canvas.id, key)[-1:]]
                let_go = getattr(native, "lost", 0) if key not in made else 0
                forgive = getattr(native, "forgive", None)
                if let_go and forgive is not None and not any(
                        k == key and not getattr(cb, "every_s", 0.0) for (cb, _s), k in zip(outputs, keys)):
                    forgive(canvas.id, key, let_go)  # the ones between were never wanted
                if frames:
                    try:
                        callback(frames[-1])
                    except Exception:
                        log.exception("frame tap for %s failed", canvas.id)
                continue
            self._busy_at = self._tick_now  # its frames pass through here: every tick has work
            self._handed = True
            if key not in made:
                made[key] = [frame if key[1] else Frame(canvas.id, key[0][0], key[0][1], frame[0], frame[1], "nv12")
                             for frame in native.take_outputs(canvas.id, key)]
                lost[key] = getattr(native, "lost", 0)
                if lost[key] and all(getattr(getattr(cb, "__self__", None), "paused_since", None) is not None
                                     for (cb, _s), k in zip(outputs, keys) if k == key):
                    # Every taker rests (a stream with all its places reconnecting): frames nobody would have
                    # used. 53 warnings on the user's stream, only while its encoders rested (2026-11-27).
                    forgive = getattr(native, "forgive", None)
                    if forgive is not None:
                        forgive(canvas.id, key, lost[key])
                    lost[key] = 0
            if lost[key]:  # frames the engine let go of: the recorder or stream counts them as dropped
                count = getattr(getattr(callback, "__self__", None), "frames_lost", None)
                if count is not None:
                    count(lost[key])
            for frame in made[key]:
                try:
                    callback(frame)
                except Exception:
                    log.exception("frame tap for %s failed", canvas.id)

    def _python_draws(self, native, taps: dict) -> bool:
        return self._why_python(native, taps) is not None

    def slow_drawing(self) -> tuple[str, float] | None:
        """What has had Python draw the picture next to the native engine, and for how many seconds, or None.
        Stream doctor tells the streamer when it lasts (app/doctor.py _slow_drawing)."""
        since, why = self._slow_since, self._slow_why
        if since is None or why is None:
            return None
        return why, max(0.0, time.perf_counter() - since)

    def slow_sources(self) -> dict[str, float]:
        """Sources drawn less often because each picture takes over SOURCE_BUDGET_MS: {source id: average ms}."""
        every = dict(self._source_every)
        return {sid: ms for sid, ms in dict(self._source_ms).items() if every.get(sid, 1) > 1}

    def _why_python(self, native, taps: dict) -> str | None:
        """With the native engine drawing the previews: does Python's compositor still draw anything this tick
        (an output, a screenshot, a transition, Build's edited bloom, the Part editor, a canvas the native engine
        doesn't show)? If not, it skips the sprigs too. Returns what it draws for, or None."""
        from sprigcast.render.native_bridge import native_soon, native_transition

        # (A switch waiting for a picture isn't a reason: the engine draws the bloom held, and the sources waited
        # for are copied for Python's compositor on their own, see `awaited` in _tick. Counting it as one had
        # Python draw every sprig and copy every source of every canvas for the whole wait.)
        editing = self.editing_part
        if self._grabs or (editing and not self._engine_shows(native, PART_VIEW)
                           and not self._just_opened(PART_VIEW, editing)):
            return "a picture asked for" if self._grabs else "the sprig open in Build"
        canvases = {c.id for c in self._collection.canvases if c.enabled}
        riding = {f"view:{name}" for names in self._riders.values() for name in names}
        for key in {*taps, *self._riders}:
            if key in riding:
                continue  # served with its canvas
            outputs = [*taps.get(key, ()), *self._rider_outputs(key, taps)]
            if key.startswith("clean:") and self._engine_cleans(native, key[6:], outputs) is not None:
                continue  # Source record's copy, drawn by the engine
            if key.startswith("view:") and outputs and all(size is None for _cb, size in outputs) \
                    and self._engine_shows(native, key[5:]):
                continue  # a projector, drawn by the engine and copied back like a preview
            if not key.startswith("view:") and key not in canvases:
                return key  # a screenshot, source record, or the like
            if not native.serves(key, self._output_keys(native, outputs)):
                return key  # a projector, an output only Python can make, or a view with no engine slot left
        if any(not native_transition(r) and not native_soon(r) for r in self._transitions.values()):
            return "a transition"  # a stinger or move transition that is Python's
        active = self._collection.active_scenes
        if any(scene_id != active.get(canvas_id) and not self._engine_shows(native, STAGED_VIEW + canvas_id)
               and not self._just_opened(STAGED_VIEW + canvas_id, scene_id)
               for canvas_id, scene_id in self.staged.items()):
            return "Build's edited bloom"  # when the engine has no canvas slot left for it
        return next((c.id for c in self._collection.canvases if c.enabled and not native.draws(c.id)), None)

    def _preview_size(self, key: str, canvas_size: tuple[int, int]) -> tuple[int, int] | None:
        """The size to copy a preview at, or None for full size (shown big, or size unknown)."""
        want = self.preview_sizes.get(key)
        if not want:
            return None
        cw, ch = canvas_size
        scale = max(want[0] / cw, want[1] / ch)
        if EXACT_PREVIEWS:
            # Python draws (Mac, Linux): the GPU shrinks the copy to exactly the pixels the preview covers, so the
            # window copies it as it is. A full or 1/16-step copy had the window smooth every pixel of it on every
            # frame: ~85% of a core idle on the 2018 MacBook Pro (Bramble, build 41, 2026-12-04).
            if scale >= 0.995:
                return None
            return max(16, min(cw, int(want[0]))), max(16, min(ch, int(want[1])))
        if scale >= 0.85:
            return None
        scale = math.ceil(scale * 16) / 16  # steps of 1/16, so resizing the window doesn't churn GPU targets
        return max(16, round(cw * scale)), max(16, round(ch * scale))

    def _preview_frame(self, compositor, target_id: str, canvas_size: tuple[int, int], now: float) -> Frame | None:
        self.readbacks += 1
        size = self._preview_size(target_id, canvas_size)
        if size is None:  # shown big: a full-size copy
            keep = getattr(compositor, "previewed_full", None)  # test stand-ins may not have it
            if keep is not None:
                keep(target_id)
            data, drawn = self._read_full(compositor, target_id, now)
            return None if data is None else Frame(target_id, *canvas_size, data, drawn)
        if self.wait_free:
            data, drawn = compositor.read_scaled_later(target_id, size, now, now, optional=True)
            return None if data is None else Frame(target_id, size[0], size[1], data, drawn, canvas_size=canvas_size)
        return Frame(target_id, size[0], size[1], compositor.read_scaled(target_id, size), now, canvas_size=canvas_size)

    def _preview_peek(self, key: str, now: float) -> bool:
        """_preview_due without taking it: whether this tick copies that preview."""
        wanted = self.previews
        if wanted is not None and key not in wanted:
            return False
        return now >= self._preview_at.get(key, -1.0) + 1.0 / self.preview_fps - 0.002

    def _tap_peek(self, callback, canvas_fps: int, now: float) -> bool:
        """_tap_due without taking it."""
        cap = _tap_fps(callback)
        if not cap or canvas_fps <= cap:
            return True
        return now - self._tap_last.get(id(callback), -1.0) >= 1.0 / cap - 0.25 / canvas_fps

    def _draws_now(self, taps: dict, now: float) -> bool:
        """Whether Python's compositor draws anything this tick that can show a sprig. On the Mac (Python's engine)
        every sprig was drawn 60 times a second while the previews were copied 15-30 times and nothing was live or
        recording: the 2018 MacBook Pro's graphics card sat at 100% at rest (sprigs up to 36.6 ms a frame, V1
        build 7, 2026-12-05). Anything unusual (a switch, a fade, a screenshot, the sprig editor) draws as before."""
        if self._grabs or self._transitions or self._state_fades or self._leaf_moves or self._waking \
                or self.editing_part:
            return True
        canvases = {c.id: c for c in self._collection.canvases if c.enabled}
        for key, callbacks in taps.items():
            canvas = canvases.get(key)
            if canvas is None or any(self._tap_peek(cb, canvas.fps, now) for cb, _size in callbacks):
                return True  # a view, screenshot or clean copy, or an output taking this frame
        for cid, canvas in canvases.items():
            if self._preview_peek(cid, now) or (self.staged.get(cid) and self._preview_peek(f"next:{cid}", now)):
                return True
        return False

    def _preview_due(self, key: str, now: float, early: float = 0.0) -> bool:
        """True when the UI shows this preview and its last copy is at least 1/preview_fps old (or will be within
        `early` seconds: taken with a frame that is drawn anyway)."""
        wanted = self.previews
        if wanted is not None and key not in wanted:
            return False
        due = self._preview_at.get(key, -1.0) + 1.0 / self.preview_fps - 0.002 - early
        if now < due:
            self._next_preview = min(self._next_preview, due)
            return False
        self._preview_at[key] = now
        self._next_preview = min(self._next_preview, now + 1.0 / self.preview_fps - 0.002)
        return True

    def _sprig_plan(self, collection: SceneCollection) -> _SprigPlan:
        """What the sprigs pass needs that only changes with the collection, worked out once per collection.

        The heavy run (2026-11-17, 17 sprigs on two canvases) spent 11-120 ms a frame in this pass. Most of it
        was Python, not drawing: every frame made a deep copy of each sprig as its Live state shows it, and
        looked up every placement of every sprig once per sprig drawn. The engine gets a new collection object
        for every change, so all of that holds until the next one."""
        plan = getattr(self, "_plan", None)
        if plan is not None and plan.collection is collection:
            return plan
        order = []
        for part in collection.part_order():
            if any(collection.contains(inner, part.id) for inner in collection.parts_inside(part)):
                continue  # a part inside itself: never drawn
            canvas = next((c for c in collection.canvases if c.id == part.canvas), None)
            if canvas is None:
                continue
            main = collection.main_part(part)
            tweaks = [s for s in collection.sources if collection.part_of(s) is main and collection.hidden_here(s)]
            order.append((part, (canvas.width, canvas.height), tweaks))
        placements = []  # (placement source id, canvas id, shape id) for every sprig placement
        for source in collection.sources:
            part = collection.part_of(source)
            if part is None:
                continue
            for canvas in collection.canvases:
                placements.append((source.id, canvas.id, collection.shape_for(part, canvas.id).id))
        self._plan = plan = _SprigPlan(collection, order, placements)
        return plan

    def _sprig_view(self, plan: _SprigPlan, collection: SceneCollection, part):
        """_state_view, kept for the collection while no state fade runs (a fade's view changes every frame)."""
        main_id = collection.main_part(part).id
        if self._state_fades.get(main_id) is not None or any(pid == main_id for pid, _sid in self._leaf_moves):
            return self._state_view(collection, part)
        view = plan.views.get(part.id)
        if view is None:
            view, fades = self._state_view(collection, part)
            if fades is not None:
                return view, fades
            plan.views[part.id] = view
        return view, None

    def _part_sources(self, textures: dict, compositor=None) -> dict:
        """(placement source id, canvas id) -> texture of the part's layout for that canvas. A frozen placement
        gets the copy made the first time this tick's picture of it was ready (see _freezes)."""
        out = {}
        if not textures:
            return out
        frozen = self._frozen
        holds = frozen and getattr(compositor, "held", None) is not None
        for source_id, canvas_id, shape_id in self._sprig_plan(self._collection).placements:
            texture = textures.get((source_id, shape_id), textures.get(shape_id))
            if texture is None:
                continue
            freeze = frozen.get(source_id) if holds else None
            if freeze is not None:
                held = compositor.held.get((source_id, canvas_id))
                if held is not None and held[0] == freeze:
                    texture = held[1]
                else:
                    texture = compositor.hold_copy((source_id, canvas_id), freeze, texture)
            out[(source_id, canvas_id)] = texture
        return out

    def _item_holds(self, compositor) -> dict[str, object]:
        """Which items are frozen on their own this tick (item key -> which freeze), told to Python's compositor.
        The native engine gets them with its snapshot (NativeCanvases.sync's holds)."""
        freezes = self._item_freezes
        if not freezes and not self._item_frozen and not getattr(compositor, "item_holds", None):
            return self._item_frozen
        wall = time.time()
        frozen = {key: token for key, (token, until) in freezes.items() if not until or wall < until}
        if frozen != self._item_frozen:
            self._item_frozen = frozen
        hold_items = getattr(compositor, "hold_items", None)  # (a compositor made anew is told again)
        if hold_items is not None and compositor.item_holds != self._item_frozen:
            hold_items(self._item_frozen)
        return self._item_frozen

    def _freezes(self, compositor) -> dict[str, object]:
        """Which sources and sprig placements are frozen this tick (source id -> which freeze), and let go of
        what the ones that ended held. A hold counts from the first tick that counts itself after it was asked for."""
        holds, filters = self._holds, self._freeze_filters
        if not holds and not filters:
            if self._frozen or self._caught:
                self._frozen, self._caught = {}, {}
            if getattr(compositor, "held", None):
                compositor.let_go_held({})
            return self._frozen
        frozen: dict[str, object] = {}
        wall, clock, tick = time.time(), time.perf_counter(), self._ticks
        for source_id, (key, until) in filters.items():
            if not until or wall < until:
                frozen[source_id] = key
        ended = False
        for source_id, (token, start, until) in holds.items():
            if clock >= until:
                ended = True
            elif start <= tick:
                frozen[source_id] = token
        if ended:  # forget holds whose time is up
            with self._holds_lock:
                self._holds = {k: v for k, v in self._holds.items() if v[2] > clock}
        self._frozen = frozen
        if self._caught:
            self._caught = {k: v for k, v in self._caught.items() if frozen.get(k) == v}
        if getattr(compositor, "held", None):
            compositor.let_go_held(frozen)
        return frozen

    def _warm_up(self, compositor) -> None:
        """Draw one frame before the clock starts. The graphics driver finishes its shaders and makes the
        sprig and canvas textures on the first draw: in the soak that first frame took a second, counted
        as a late frame and a hitch at start."""
        began = time.perf_counter()
        try:
            self._tick(compositor, began)
        except Exception:
            log.exception("first frame failed")  # the loop reports what keeps failing
        log.info("first frame drawn in %.0f ms", 1000 * (time.perf_counter() - began))

    def _budget_allows(self, source_id: str) -> bool:
        """A source over its time budget is asked for a frame only every few ticks (see _charge)."""
        every = self._source_every.get(source_id, 1)
        return every <= 1 or (self._ticks + hash(source_id)) % every == 0

    def _charge(self, source_id: str, source, spent: float) -> None:
        """Keep each source's average time per frame. One averaging over SOURCE_BUDGET_MS (a plugin that
        paints every frame: Death count took 15-24 ms while animating) is drawn every 2nd-4th tick, so the
        canvas, the encoders and the sound stay on time; its animation just moves in bigger steps."""
        # One frame counts at most CHARGE_CAP_MS: a single long one is a stall it waited out (Python's lock held
        # elsewhere, "everything waited"), not what the source costs. Charged in full, one 237 ms media frame on
        # the PC (2026-11-18) had it drawn every 4th frame for 0.8 s afterwards. A source steadily slow still
        # averages up to the cap and is drawn less often.
        avg = self._source_ms.get(source_id, 0.0) * 0.9 + min(1000 * spent, CHARGE_CAP_MS) * 0.1
        self._source_ms[source_id] = avg
        before = self._source_every.get(source_id, 1)
        every = min(4, max(1, math.ceil(avg / SOURCE_BUDGET_MS))) if avg > SOURCE_BUDGET_MS else 1
        if getattr(source, "kind", "") in OWN_PACE_KINDS:
            # A camera costs only when its next picture comes: a 30 fps FaceTime HD on a 60 fps canvas averaged
            # 3.6-6.1 ms and flipped between every frame and every 2nd, which skipped and doubled its pictures
            # (Mac build 36, row 214). Asking less often saves nothing it wouldn't skip by itself.
            every = 1
        if every < before and avg > (every * SOURCE_BUDGET_MS) * BUDGET_MARGIN:
            every = before  # only back to drawing more often once well under: Instant replay at 5.1-5.2 ms
            # switched 6 times in 6 s in the 2026-11-17 heavy run
        if every != before:
            # Back too soon: Chat Walkers at 3.7 to 5.3 ms went back and forth 170 times in 15 minutes on Mikedog151's
            # E2-7110 (SC-UAMXJJ, 2026-12-29), uneven walking. One that needs slowing again right after it went back
            # keeps the slower, even pace for BUDGET_HOLD_S. SPRIGCAST_NO_STEADY_PACE=1: as before.
            pace = getattr(self, "_pace", None)
            if pace is None:
                pace = self._pace = {}
            back_at, hold_until = pace.get(source_id, (float("-inf"), float("-inf")))
            at = time.monotonic()
            if every < before and at < hold_until:
                every = before
            elif every < before:
                pace[source_id] = (at, hold_until)
            elif at - back_at < BUDGET_BACK_S and not os.environ.get("SPRIGCAST_NO_STEADY_PACE"):
                pace[source_id] = (back_at, at + BUDGET_HOLD_S)
        if every != before:
            self._source_every[source_id] = every
            # A slow-down and the recovery after it are both said, then nothing more for BUDGET_LOG_S; the next line
            # says how often it changed meanwhile. A window capture at 4-5 ms went back and forth about 10 times a
            # minute, 101 lines in 10 minutes (PC 2026-11-25).
            quiet = getattr(self, "_budget_quiet", None)
            if quiet is None:
                quiet = self._budget_quiet = {}
            now = time.monotonic()
            since, said, missed = quiet.get(source_id, (now, 0, 0))
            if now - since >= BUDGET_LOG_S:
                since, said = now, 0
            line = None
            if every > 1 and source_id not in self._budget_logged:
                self._budget_logged.add(source_id)
                line = ("source %s (%s) takes %.1f ms a frame: drawing it every %d frames to keep the canvas on "
                        "time%s", source_id, source.kind, avg, every)
            elif every == 1 and source_id in self._budget_logged:
                self._budget_logged.discard(source_id)
                line = ("source %s (%s) back to every frame (%.1f ms a frame)%s", source_id, source.kind, avg)
            if line is not None:
                if said < 2:
                    log.info(line[0], *line[1:], _since(missed))
                    said, missed = said + 1, 0
                else:
                    missed += 1
                quiet[source_id] = (since, said, missed)

    def _mark(self, name: str) -> None:
        now = time.perf_counter()
        marks = self._marks
        if (marks and now - marks[-1][1] >= SLOW_STEP_S and not getattr(self, "_window_at", "")
                and now - getattr(self, "_window_looked", float("-inf")) >= WINDOW_LOOK_S):
            # Settings opening made "sprigs" take 14 ms on the PC (2026-11-17) with nothing slow in the step
            # itself: it waited for Python's lock. Where the window's thread is right after says who held it.
            # At most once every WINDOW_LOOK_S: reading every thread's stack holds Python's lock (~4 ms on a fast
            # PC, ~15 ms on Mikedog151's E2-7110), and on a PC where every frame runs slow it was asked every frame,
            # taking the lock from the window exactly when it was already behind (build 48, a 26 s freeze opening
            # Garden Check while live, report SC-6WN4A4).
            self._window_looked = now
            self._window_at = pacing.window_at()
        marks.append((name, now))

    def _report_sources(self) -> None:
        """Every source's size and status, for the window: once a second, and as soon as an alert's box changes."""
        self._box_changed = False
        try:
            self.events.put(SourceInfo(
                sizes={sid: size_of(src) for sid, src in self._sources.items()},
                statuses={sid: "idle" if src.idle and src.status == "ok" else src.status
                          for sid, src in self._sources.items()},
                idle=frozenset(sid for sid, src in self._sources.items() if src.idle),
                asleep=frozenset(sid for sid, src in self._sources.items() if getattr(src, "asleep", False)),
                unmeasured=frozenset(sid for sid, src in self._sources.items()
                                     if getattr(src, "measured", True) is False
                                     or (not hasattr(src, "measured") and getattr(src, "asleep", False)))))
        except Exception:  # the report must never end the drawing thread
            log.exception("source report failed")

    def _follow_rate(self, fps: int) -> None:
        """The native engine and captures follow the drawing rate when it changes."""
        self._drawing_rate = fps
        native = self._native
        if native is not None and not native.failed and getattr(native, "fps", fps) != fps:
            try:
                native.engine.set_rate(fps, 1)
                native.fps = fps
            except Exception as exc:  # noqa: BLE001 (it keeps its old rate; drawing still follows)
                log.warning("native engine: couldn't change its rate to %d fps: %s", fps, exc)
        for source in list(self._sources.values()):
            if hasattr(source, "canvas_fps"):
                source.canvas_fps = fps

    def _where(self) -> str:
        """The last frame's slowest steps, for the late-frame log line."""
        marks = getattr(self, "_marks", None)
        if not marks:
            return ""
        steps = sorted(((b[1] - a[1], b[0]) for a, b in zip(marks, marks[1:])), reverse=True)[:3]
        text = ", ".join(f"{name} {1000 * spent:.1f}" for spent, name in steps if spent >= 0.0005)
        slow = getattr(self, "_slowest_source", None)
        if slow and slow[1] >= 0.002:
            text += f"; slowest source {slow[0]} {1000 * slow[1]:.1f}"
        rest = getattr(self, "_slowest_rest", None)
        if rest and rest[2] >= 0.002:
            text += f"; {rest[1]} {rest[0]} {1000 * rest[2]:.1f}"
        pruned = getattr(self, "_pruned", 0)
        if pruned and any(name == "letting go of idle copies" for name, _t in marks):
            text += f"; let go of {pruned} idle copies"
        text += self._waited(marks)
        window = getattr(self, "_window_at", "")
        if window:  # a step held up by Python's lock: what the window's thread was doing then
            text += f"; window at {window}"
        return f" ({text})" if text else ""

    def _waited(self, marks) -> str:
        """For the late-frame line: a long frame in which this thread hardly ran. Its slowest step is then only
        where it stood while it waited (for Python's lock, held by the window's thread, or for a turn on a busy
        PC), not work of that step: "vertical streams and recordings 406.0" on the PC was a web panel's browser
        being made on the window's thread, with every processor busy (2026-11-21, on a stream)."""
        started = getattr(self, "_ran_from", None)
        if started is None or len(marks) < 2:
            return ""
        took = marks[-1][1] - marks[0][1]
        worked = max(0.0, time.thread_time() - started)
        if took < WAITED_S or worked > took / 2:
            return ""
        return f"; this thread ran {1000 * worked:.0f} ms of the {1000 * took:.0f} and waited the rest"

    def _engine_pace(self) -> tuple | None:
        """The native engine's own (clock, frames drawn, frame times missed, ms a frame) while it draws every
        picture and hands every recording and stream its frames itself; None while anything is drawn by, or
        passes through, Python. Then a tick of this thread that comes late costs the stream nothing, and the frame
        rate SprigCast shows (Stats: the status bar, the Stream doctor, the stream report) is the engine's. Live
        2026-11-21: "The preview runs at 42 of 60 fps" stopped an app's go-live, and the report said 54 fps at
        every bloom switch, from this thread's ticks while the engine drew all 60."""
        native = self._native
        if native is None or native.failed or self._python_drew or getattr(self, "_handed", False):
            return None
        return getattr(native, "pace", None)

    def _rests(self, now: float) -> bool:
        """This tick has nothing to do: the native engine draws, scales and hands every frame to the encoders by
        itself, no source of Python's made a picture lately, nothing was asked since the last working tick and
        no preview is due yet. SPRIGCAST_NO_REST=1: every tick works, as before."""
        if self._stirred or os.environ.get("SPRIGCAST_NO_REST") or now - self._busy_at < REST_CALM_S or self._refresh_outputs or self._release_later \
                or self._grabs or self._transitions or self._state_fades or self._leaf_moves or self._waking \
                or self._held_clears or self._woke \
                or self._missed or self._failing:
            return False
        native = self._native
        if native is None or native.failed or self._python_drew:
            return False
        slack = 0.25 * self._interval
        return now + slack < min(self._next_preview, self._worked_at + REST_MAX_S)

    def _ask_sources(self, compositor, now: float, frozen: dict, sources) -> None:
        """Ask these sources ((id, source) pairs) for their next picture and hand it to the engine, or keep it for
        Python's compositor."""
        slowest = ("", 0.0)
        textures = getattr(compositor, "textures", {})
        woke = bool(self._woke or self._waking)  # a bloom is coming back: first pictures are spread out
        # Sources a switch is waiting on: only these are copied for Python's compositor while it waits (their
        # textures there are what ends the wait). Every other source stays with the engine: copying them all
        # made a switch on one canvas cost the other canvas a read-back of each video (media 10.8 ms a frame).
        awaited = set().union(*(ids for _o, _t, ids in self._waking.values())) if self._waking else ()
        first_bytes, waking = 0, []
        native = self._native if self._native is not None and not self._native.failed else None
        cards = self._stand_by
        for source_id, source in sources:
            freeze = frozen.get(source_id) if frozen else None
            if cards is not None and stand_by_frames.wanted(getattr(source, "settings", None)):
                self._stand_by_tick(source_id, source, native, compositor)
                continue
            if cards is not None and cards.drop(source_id):
                self._missed.pop(source_id, None)  # (a card held for Python's compositor isn't its picture)
                self._held_back.pop(source_id, None)
            # A video the engine's own player decodes: the native engine takes its pictures itself, frame by frame
            # (not while it is frozen or asleep: then it keeps the picture it has).
            player = None if source.asleep else getattr(source, "engine_player", None)
            # Frozen, a player is let go (it keeps its picture); a browser page's block or a capture stays, held, so
            # the page isn't left waiting for the engine to take its pictures, and a capture needn't start over.
            if freeze is not None and not (isinstance(player, str) or getattr(player, "holds", False)):
                player = None
            direct = native is not None and native.attach_media(source_id, player, held=freeze is not None)
            if direct and hasattr(type(source), "engine_layout"):
                # A player shared with other sources may play bigger than this one is laid out (one camera, two
                # modes): the engine draws it at this source's size, where its border is.
                native.media_size(source_id, source.engine_layout)
            if source.asleep or not self._budget_allows(source_id) or (
                    self._failing and now < self._failing.get(source_id, 0.0)):
                if freeze is not None and source_id in textures:
                    self._caught.setdefault(source_id, freeze)  # its picture now is the frozen one, as on screen
                elif source.asleep and self._missed:
                    self._missed.pop(source_id, None)
                continue
            began = time.perf_counter()
            missed = self._missed.pop(source_id, None) if self._missed and freeze is None else None
            try:
                # (A capture the engine does itself isn't copied for a waiting switch either: the engine says
                # when it has a picture, see _has_picture. Its copy is a read-back from the card.)
                if direct and not self._python_drew and (
                        source_id not in awaited or hasattr(type(source), "engine_shows")):
                    source.engine_tick()  # nothing of Python's shows it this tick: no picture is copied at all
                    frame = None
                else:
                    frame = source.video_frame()
                    if frame is not None:  # a plugin with nothing to show now: Build shows its sample instead
                        box = (*source.size, getattr(source, "measured", False)) if getattr(
                            type(source), "box_follows", False) else None
                        if box is not None and box != self._boxes.get(source_id):
                            self._boxes[source_id] = box
                            self._box_changed = True
                        was_idle = source.idle
                        source.idle = type(frame) is _Clear
                        if not source.idle:
                            source.measured = True  # its size is its card's now (see SourceInfo.unmeasured)
                        elif not hasattr(source, "measured"):
                            source.measured = False
                        if was_idle != source.idle:
                            frame = self._triggered(source_id, frame, showing=not source.idle)
                    frame = self._hold_clear(source_id, frame)
            except Exception as exc:  # this source's problem only: the canvas keeps its last picture of it
                self._failing[source_id] = now + FAIL_RETRY_S
                self._source_failed(source_id, source, "video_frame", exc)
                continue
            if self._failed_said and (source_id in self._failing or self._failed_said.get(
                    source_id, ("",))[0] in ("video_frame", "wake")):
                self._source_works_again(source_id, source)
            if freeze is not None and self._caught.get(source_id) == freeze and source_id in textures:
                if frame is not None:  # frozen: it keeps the picture it had (the source runs on, unseen)...
                    self._missed[source_id] = frame  # ...and shows its newest once it's let go: a text or
                frame = None  # Death count only sends a picture when it changes
            elif freeze is not None:
                self._caught[source_id] = freeze  # this frame (or the one it has, if none came) is the frozen one
            if frame is None and missed is not None:
                frame = missed
            if frame is not None and woke and source_id not in textures:
                # A first picture after a wake: at most FIRST_UPLOAD_BYTES of them a tick, the rest the next tick
                # (the switch waits for them, see _wait_for_waking). All at once they held the PC's switch frame
                # 130-220 ms (2026-11-18): every GIF, video and card of the bloom copied to the card in one tick.
                if first_bytes >= FIRST_UPLOAD_BYTES:
                    self._missed[source_id] = frame
                    frame = None
                else:
                    first_bytes += getattr(frame, "nbytes", 0)
            if frame is not None:
                if WHOLE_TICKS:
                    self._busy_at = now  # a picture made in Python: while they keep coming every tick works
                else:
                    self._painting[source_id] = now
                layout = size_of(source) if getattr(source, "sharp", False) or getattr(source, "shrinks", False) else None
                if native is not None and not self._python_drew and source_id not in awaited and freeze is None:
                    # Python's compositor drew nothing last tick: only the engine gets it. Python's copy waits
                    # here (the newest only) for a tick it draws again. The native simple run (2026-11-17) had
                    # every camera picture sent to both, ~3x the default engine's CPU.
                    self._held_back[source_id] = (frame, source.channel_order, layout)
                    if not getattr(compositor, "opened", True):
                        compositor.newer_waits(source_id)
                else:
                    self._held_back.pop(source_id, None)
                    self._upload(compositor, source_id, frame, source.channel_order, layout)
                if native is not None and not direct:
                    self._to_engine(native, source_id, source, frame, source.channel_order, layout)
                elif self._again is not None and not direct:  # the engine is being started again: it gets this one
                    self._again.pictures[source_id] = (frame, source.channel_order, layout)
            spent = time.perf_counter() - began
            self._charge(source_id, source, spent)
            if spent > slowest[1]:
                slowest = (source_id, spent)
            if self._woke and spent >= WAKE_LOG_S:
                waking.append(f"{source_id} {1000 * spent:.1f}{'' if frame is not None else ' (no picture)'}")
        self._slowest_source = slowest
        if waking:  # every slow source of a frame that woke some: "(no picture)" means it waited, not drew
            log.info("waking frame: %s", ", ".join(waking))

    def _light_tick(self, compositor, now: float) -> bool:
        """A tick that would rest but for a plugin painting (a critter's film, walkers, a countdown): asks those that
        made a picture in the last REST_CALM_S for their next and leaves the rest of the tick out. The engine has
        them in place already, so walking every bloom, sprig and source 30 times a second was for nothing: critters
        coming on took this thread from 8 to 28% of a core on Mikedog151's E2-7110 (SC-UAMXJJ, 2026-12-29). A picture
        of another size, or one that came or went, asks for a whole tick next. SPRIGCAST_WHOLE_TICKS=1: never."""
        if not self._painting:
            return False
        self._painting = {sid: at for sid, at in self._painting.items() if now - at < REST_CALM_S}
        lively = [(sid, self._sources[sid]) for sid in self._painting if sid in self._sources]
        if not lively:
            return False
        self.light_ticks += 1
        self._ticks = getattr(self, "_ticks", 0) + 1
        idle = [source.idle for _sid, source in lively]
        self._ask_sources(compositor, now, self._freezes(compositor), lively)
        if self._box_changed or idle != [source.idle for _sid, source in lively] or any(
                size_of(source) != self._last_sizes.get(sid) for sid, source in lively):
            self._stirred = True
        return True

    def _tick(self, compositor, now: float) -> None:
        self._marks = [("start", time.perf_counter())]
        self._ran_from = time.thread_time()  # this thread's own processor time, for _waited
        self._window_at = ""
        self._tick_now = now
        self._drawing_on = compositor
        if self._again is not None and self._engine_again(compositor, now):
            return
        if self._rests(now):
            if self._light_tick(compositor, now):
                return
            self.rested_ticks += 1
            if not self._rest_said:
                self._rest_said = True
                log.info("the render thread rests between previews while the native engine carries the picture")
            return
        self._stirred = False
        self._handed = False
        self._worked_at = now
        if self._busy_at == float("-inf"):
            self._busy_at = now  # the first tick: calm is counted from here
        self._next_preview = float("inf")
        compositor.time = now
        if self._release_later:
            self._release_unused(compositor)
            self._mark("letting go of textures")
        if self._refresh_outputs:
            self._refresh_outputs = False
            if self._native is not None and not self._native.failed and self._native.reset_outputs() is False:
                self._refresh_outputs = True  # the engine's frame is stuck: once it's going again
                if not self._refresh_waiting:
                    log.warning("outputs are made again once the native engine's frame is unstuck")
                self._refresh_waiting = True
            else:
                self._refresh_waiting = False
                prune = getattr(compositor, "prune", None)
                self._pruned = prune(0.0) if prune is not None else 0
                log.warning("outputs made again: %d of Python's output copies let go", self._pruned)
            self._mark("making outputs again")
        if getattr(compositor, "_to_free", None):  # spares past their time: a few each frame (Compositor.free_some)
            compositor.free_some()
        if now - self._pruned_at > 1.0:  # a recording or source record that ended leaves its targets idle
            self._pruned_at = now
            prune = getattr(compositor, "prune", None)  # test stand-ins may not have it
            if prune is not None:
                self._pruned = prune()
                self._mark("letting go of idle copies")
        self._rest_sources(compositor, now)
        self._mark("waking and pausing")
        self._show_hidden()
        self._mark("telling sources shown or hidden")
        self._ticks = getattr(self, "_ticks", 0) + 1
        frozen = self._freezes(compositor)
        self._item_holds(compositor)
        self._ask_sources(compositor, now, frozen, self._sources.items())
        native = self._native if self._native is not None and not self._native.failed else None
        self._mark("sources")
        with self._taps_lock:
            taps = {canvas_id: list(callbacks) for canvas_id, callbacks in self._taps.items() if callbacks}
        sizes = {source_id: size_of(source) for source_id, source in self._sources.items()}
        self._last_sizes = sizes  # (source_size: one look, any thread)
        self._served_views = set()
        view_fx = self.view_effects
        if view_fx is not self._view_fx_seen and hasattr(compositor, "effects"):  # the Filters window's looks
            self._view_fx_seen = view_fx
            compositor.effects = {**self._base_effects, **view_fx} if view_fx else self._base_effects
        if native is not None:
            self._engine_views, self._riders = self._native_views(taps, sizes)
            from sprigcast.render.native_bridge import native_soon, native_transition

            if self._face_feed is None:  # the face finder: idle (one check) until a meme or face filter wants faces
                from sprigcast.render.native_faces import FaceFeed

                self._face_feed = FaceFeed()
            if self._face_feed:
                try:
                    self._face_feed.wear(native.worn_parts, self._worn.layers, time.monotonic())
                    self._face_feed.tick(self._collection)
                except Exception:  # never the engine's problem: faces stop for this run (Oak)
                    log.exception("faces: the face feed failed, so memes and face filters go without faces")
                    self._face_feed = False
            # What a plugin draws on a camera's own picture (core/worn.py): right after the faces it follows.
            awake = {sid for sid in self._visible if sid in self._sources and not self._sources[sid].asleep} \
                if worn.all_on() else ()
            if self._worn.tick(native, sizes, awake, frozen, getattr(self._face_feed, "on_camera", {}) or {},
                               time.monotonic(), keep=bool(self._transitions)):
                self._busy_at = now
            stingers = {r.stinger.id: r.stinger.engine_player for r in self._transitions.values()
                        if r.stinger is not None and native_transition(r)}
            for sting_id, player in stingers.items():  # a stinger's clip: drawn by the engine from its player
                native.attach_media(sting_id, player)
            native.forget_gone({*self._sources, *stingers, *self._worn.ids()})
            # A stinger waiting for its clip: the engine goes on showing the bloom it changes from (native_soon).
            kept = {cid: r.outgoing for cid, r in self._transitions.items() if native_soon(r)}
            kept.update({cid: w[0] for cid, w in self._waking.items()})
            native.sync(self._collection, getattr(compositor, "effects", {}), self._state_view,
                        bool(self._state_fades or self._leaf_moves),
                        {cid: r for cid, r in self._transitions.items() if cid not in self._waking}, self._wipe_map,
                        views=self._engine_views, held=kept, move_pieces=self._move_layout,
                        holds=self._item_frozen, split=getattr(compositor, "split_sources", frozenset()),
                        worn=self._worn.layers, **self._left_out_deep())
            native.check(now)
            sprigcore_drain()
            if self._again is not None:
                return  # it just stopped: the next tick looks for the new one
            self._mark("native engine")
        else:
            self._engine_views, self._riders = {}, {}
        self._engine_edits = self._engine_shows(native, PART_VIEW) or \
            (native is not None and self._just_opened(PART_VIEW, self.editing_part))
        why = "no native engine" if native is None else self._why_python(native, taps)
        self._python_drew = why is not None
        if native is None or why is None:
            self._slow_since = None
        else:
            if self._slow_since is None:
                self._slow_since = now
            self._slow_why = why
        said = getattr(self, "_python_said", (None, -1e9))
        if native is not None and (why is None) != (said[0] is None) and now - said[1] >= PYTHON_SAID_EVERY_S:
            # Said when it changes (at most every PYTHON_SAID_EVERY_S): the PC's log (2026-11-30) showed Python
            # drawing from the moment Filters opened, and nothing told whether the native engine took it back.
            if why is None:
                log.info("the native engine carries the picture again")
            else:
                log.info("Python draws the picture too, for %s", why)
            self._python_said = (why, now)
        if self._python_drew:
            self._busy_at = now
        if self._held_back:
            if self._python_drew or native is None:  # it draws again: it gets the newest pictures it skipped
                held_back, self._held_back = self._held_back, {}
                self._upload_held(compositor, held_back)
                self._mark("pictures held back")
            else:  # only sources still drawn keep one waiting (a bloom gone to sleep lets go of its pictures)
                self._held_back = {sid: held for sid, held in self._held_back.items()
                                   if sid in self._sources and not getattr(self._sources[sid], "asleep", False)}
        self._sprigs_held = frozenset()
        if not self._python_drew:
            self._part_textures, self._parts_used = {}, set()  # nothing Python draws this tick shows a sprig
        elif self._collection.parts() and not self._draws_now(taps, now):
            self._mark("sprigs kept")  # nothing is drawn this tick: the sprigs wait for the next frame that is
        elif self._collection.parts():
            self._render_parts(compositor, sizes, now)
        else:
            self._part_textures, self._parts_used = {}, set()
            if compositor.parts:
                compositor.parts = {}
        self._mark("sprigs")
        drawn_now: dict[str, dict] = {}  # canvas id -> its frames this tick, for canvases drawn this tick
        for canvas in self._collection.canvases:
            if not canvas.enabled:
                continue
            held = self._still_waking(compositor, canvas.id, now)
            extra = {} if held is not None else self._transition_step(compositor, canvas.id, now) or {}
            outputs = taps.get(canvas.id, ())
            shots = taps.get(f"shot:{canvas.id}", ())
            if shots:  # a screenshot: drawn without what's only for show (Snap's polaroid), if anything is
                hidden = self._not_in_screenshots()
                if not (hidden and self._render_shot(compositor, canvas, held, extra, sizes, now, shots, hidden)):
                    outputs = (*outputs, *shots)  # the canvas as it is: shares its copy
            preview = self._preview_due(canvas.id, now)
            engine_preview = False  # the native engine makes this canvas's preview
            if native is not None:
                # While a switch waits for a camera the engine draws the bloom held (sync's held), so its outputs
                # go on: dropping them each switch made new texture pools every time, and the writer on the card
                # keeps every texture it was ever handed (NVENC knows them by pointer): ~10 MB of graphics memory a
                # minute with a switch every 15 s (PC soak 2026-11-18).
                waits = held is None and native_soon(self._transitions.get(canvas.id))  # its clip isn't there yet
                native_shows = (not extra or waits or native.handles(extra)) and native.draws(canvas.id)
                wanted = self.previews is None or canvas.id in self.previews
                size = self._preview_size(canvas.id, (canvas.width, canvas.height)) or (canvas.width, canvas.height)
                native.watch(canvas.id, size if native_shows and wanted else None, self.preview_fps)
                engine_preview = native_shows
                if native_shows and preview:
                    preview = False  # the native engine drew it: Python's compositor needn't
                    got = self._take_preview(native, canvas.id)
                    if got is not None:
                        data, w, h = got
                        self.frames[canvas.id].put(Frame(canvas.id, w, h, data, now,
                                                         canvas_size=(canvas.width, canvas.height)))
                ridden = [*outputs, *self._rider_outputs(canvas.id, taps)]  # the virtual camera showing it, too
                keys = self._output_keys(native, ridden)
                native_out = native_shows and native.serves(canvas.id, keys)
                pause = getattr(native, "pause_outputs", None)
                if not native_out and pause is not None and extra and not native.handles(extra) \
                        and native.draws(canvas.id) and native.serves(canvas.id, keys):
                    pause(canvas.id, keys, canvas.downscale)  # a transition only Python draws: kept, not remade
                else:
                    native.set_outputs(canvas.id, keys if native_out else (), canvas.downscale)
                if native_out:  # recordings and streams: the frames the native engine finished since last tick
                    self._native_outputs(native, canvas, ridden)
                    self._served_views.update(self._riders.get(canvas.id, ()))
                    self._mark(f"{canvas.id} streams and recordings")  # the engine's finished frames, handed on
                    outputs = ()
            if self._again is not None and native is not None:
                return  # it stopped on this canvas: the next tick has the new one, before Python's drawing is opened
            if not self._engine_staged(native, canvas, now):
                self._render_staged(compositor, canvas, sizes, now)
            self._render_clean(compositor, canvas, sizes, now, taps.get(f"clean:{canvas.id}", ()), native)
            # Only the outputs that take this frame: the Mac's virtual camera takes every other 60 fps frame (tap_fps),
            # and counting it every tick drew and copied the canvas 60 times a second for a 30 fps camera and a 30
            # fps preview that fell on the frames between (83-92% of a core at rest, Mac build 42).
            outputs = [tap for tap in outputs if self._tap_due(tap[0], canvas.fps, now)]
            if outputs and not preview and not engine_preview:  # a frame drawn anyway: a preview due within the next frame comes with it
                preview = self._preview_due(canvas.id, now, early=1.0 / max(1, canvas.fps))
            if not outputs and not preview:
                continue  # nobody is watching or recording this canvas right now
            self._mark("canvases")  # the late-frame line splits the canvases into these steps
            compositor.render(canvas, held or self._collection.active_scene(canvas.id), sizes, **extra)
            self._mark(f"{canvas.id} drawn")
            frames: dict = {}  # nv12 size (None = RGBA) -> Frame, so outputs of one size share one readback
            drawn_now[canvas.id] = frames  # a view of this same picture (the virtual camera) reads it from here
            if preview:
                size = self._preview_size(canvas.id, (canvas.width, canvas.height))
                if size is None:  # full size: shares the RGBA copy with any output that wants one
                    shown = self._frame(compositor, canvas, None, now, frames)
                else:
                    shown = self._preview_frame(compositor, canvas.id, (canvas.width, canvas.height), now)
                if shown is not None:
                    self.frames[canvas.id].put(shown)
                self._mark(f"{canvas.id} preview copy")
            for callback, nv12_size in outputs:
                frame = self._output_frame(compositor, canvas, callback, nv12_size, now, frames)
                self._mark(f"{canvas.id} read back")
                if frame is None:
                    continue  # the first tick of a wait-free copy: its frame arrives next tick
                if native is not None and nv12_size is not None:
                    native.served(canvas.id, nv12_size, frame.time)
                try:
                    callback(frame)
                except Exception:
                    log.exception("frame tap for %s failed", canvas.id)
                self._mark(f"{canvas.id} {getattr(callback, '__qualname__', 'output')}")
        self._mark("canvases")
        tapped = [name for name in self.views if taps.get(f"view:{name}")]
        part = native is not None and self._engine_shows(native, PART_VIEW)
        self._engine_part(native, now)
        self._render_views(compositor, sizes, now, taps, drawn_now, native)
        self._mark(views_step(tapped, part))
        if self._grabs:
            self._serve_grabs(compositor, sizes)
            self._mark("snapshots")


def _tap_fps(callback) -> int:
    """The most frames a second a tap takes (its owner's tap_fps), 0 for every frame."""
    return int(getattr(getattr(callback, "__self__", None), "tap_fps", 0) or 0)


def views_step(tapped, part: bool) -> str:
    """The late-frame line's name for the views step, after what it really did. It was always called "virtual
    camera", so a tester with the camera off read 10-40 ms of waiting for Python's lock as the camera's
    (Mikedog151's R2, 2026-11-22: the camera never started that day)."""
    names = []
    if "camera" in tapped:
        names.append("virtual camera")
    if any(name != "camera" for name in tapped):
        names.append("projectors and previews")
    if part:
        names.append("sprig editor")
    return " and ".join(names) if names else "after the canvases (nothing to draw)"


class _SprigPlan:
    """Engine._sprig_plan: the sprigs pass's lookups for one collection object."""

    __slots__ = ("collection", "order", "placements", "views", "tweaked")

    def __init__(self, collection, order, placements):
        self.collection = collection
        self.order = order  # (layout, canvas size, placements with their own hidden items), inner ones first
        self.placements = placements
        self.views: dict = {}  # layout id -> the layout as its Live state shows it (no fade running)
        self.tweaked: dict = {}  # (placement source id, layout id) -> that view with the placement's hidden items


MOST_DETAIL_PIXELS = 4096  # a sharp source's picture is never drawn wider or taller than this
DETAIL_RANGE = (0.125, 4.0)


SHRINK_STEPS = (1.0, 0.5, 0.25)  # a video is decoded at its size, half or a quarter (never smaller than shown)


def sprigcore_drain() -> None:
    """The native engine's log lines into SprigCast's log."""
    from sprigcast import sprigcore

    sprigcore.drain_log()


def shrink_step(scale: float) -> float:
    """The smallest of SHRINK_STEPS that still has a pixel for every canvas pixel it covers at `scale`. Only
    whole halvings, so a video dragged bigger or smaller changes size a couple of times, not every frame."""
    for step in reversed(SHRINK_STEPS):
        if scale <= step + 1e-6:
            return step
    return 1.0


def detail_step(scale: float, size: tuple[int, int]) -> float:
    """The detail a sharp source shown at `scale` draws at: rounded UP to a step of about 19% (2 ** 0.25), so
    dragging its corner redraws it a few times, not every frame, and it's never drawn smaller than shown."""
    most = min(DETAIL_RANGE[1], MOST_DETAIL_PIXELS / max(1, size[0]), MOST_DETAIL_PIXELS / max(1, size[1]))
    scale = min(max(scale, DETAIL_RANGE[0]), most)
    step = 2.0 ** (math.ceil(math.log2(scale) * 4 - 1e-6) / 4)
    return round(min(step, most), 4)


def shown_detail(collection: SceneCollection, sizes: dict[str, tuple[int, int]]) -> dict[str, float]:
    """How many canvas pixels each source in `sizes` covers per pixel of its own, at the biggest it's placed
    anywhere in the garden: through every sprig it sits in (a sprig made half size halves what's inside it).
    Each bloom and each sprig (as Build shows it, at canvas size) is a starting point."""
    configs = {s.id: s for s in collection.sources}
    canvases = {c.id: (c.width, c.height) for c in collection.canvases}
    best: dict[str, float] = {}
    for scene in collection.scenes:
        _walk_detail(collection, configs, canvases, sizes, best, scene, 1.0, (scene.id,))
    return best


def _walk_detail(collection, configs, canvases, sizes, best, scene, factor: float, path: tuple[str, ...]) -> None:
    """shown_detail's walk (not a closure, like _walk_visible)."""
    for item in scene.items:
        config = configs.get(item.source)
        part = collection.part_of(config) if config is not None else None
        if part is not None:
            if part.id in path or len(path) >= 16:
                continue
            shape = collection.shape_for(part, scene.canvas)
            size = canvases.get(shape.canvas)
        else:
            size = sizes.get(item.source)
            shape = None
        if not size or size[0] <= 0 or size[1] <= 0:
            continue
        sx, sy = item.picture_scale(size)
        scale = factor * max(abs(sx), abs(sy))
        if shape is not None:
            _walk_detail(collection, configs, canvases, sizes, best, shape, scale, (*path, part.id))
        elif scale > best.get(item.source, 0.0):
            best[item.source] = scale


def _walk_visible(collection, configs, visible: set[str], scene, hidden: set[str], path: tuple[str, ...]) -> None:
    """Engine._visible_sources' walk. Not a closure: a nested function that calls itself is a reference
    cycle, so every frame left two for Python's cleanup to find (with the frames' sets and lists)."""
    if scene.kind == "part":
        hidden = hidden | collection.state_hidden(scene)
    for item in scene.items:
        if not item.visible or item.source in hidden:
            continue
        visible.add(item.source)
        config = configs.get(item.source)
        part = collection.part_of(config) if config is not None else None
        if part is not None and part.id not in path and len(path) < 16:
            _walk_visible(collection, configs, visible, collection.shape_for(part, scene.canvas),
                          collection.hidden_here(config), (*path, part.id))


def _plugin_kind(source) -> bool:
    """A plugin's leaf (a store plugin or your own), not a camera, picture or other built-in one: these log when
    they go on and off and when their settings change, so a problem can be traced to what was in use."""
    module = str(getattr(type(source), "__module__", "") or "")
    return module.startswith(("sprigcast.store", "sprigcast_plugin_")) or type(source).__name__ in (
        "HelperSource", "_SoundProxy")  # your own plugin's leaf, run in the plugin helper
