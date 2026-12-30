import gc
import sys
import time
import types

import pytest

from sprigcast.core import pacing


def _clock(perf_counter, **more):
    """The time module with perf_counter (and any of `more`) swapped, for one module to use: patching
    time.perf_counter itself reaches every thread in the run."""
    names = {n: getattr(time, n) for n in dir(time) if not n.startswith("_")}
    return types.SimpleNamespace(**{**names, "perf_counter": perf_counter, **more})


def test_slow_collections_are_remembered_for_the_late_frame_line(monkeypatch):
    times = [100.0, 100.002, 200.0, 200.060]
    # pacing's own clock only: patching time.perf_counter itself reached every thread, and an engine thread left
    # over from another test died of StopIteration in retire._stop (Linux CI 2026-12-11)
    monkeypatch.setattr(pacing, "time", _clock(lambda: times.pop(0) if len(times) > 1 else times[0]))
    monkeypatch.setattr(pacing, "last_pause", (0.0, 0.0, 0))
    pacing._on_gc("start", {"generation": 0})
    pacing._on_gc("stop", {"generation": 0, "collected": 3})  # 2 ms: not worth a mention
    assert pacing.pause_since(99.0) == ""
    pacing._on_gc("start", {"generation": 2})
    pacing._on_gc("stop", {"generation": 2, "collected": 10})  # 60 ms
    assert pacing.pause_since(199.9) == "; python cleanup 60 ms"
    assert pacing.pause_since(200.1) == ""  # ended before this frame began


def test_tame_gc_freezes_start_up_objects():
    before = gc.get_threshold()
    try:
        pacing.tame_gc()
        assert gc.get_freeze_count() > 0
        assert gc.get_threshold()[0] == pacing.GEN0_THRESHOLD
    finally:
        gc.unfreeze()
        gc.set_threshold(*before)


def test_watch_gc_is_added_once():
    try:
        pacing.watch_gc()
        pacing.watch_gc()
        assert gc.callbacks.count(pacing._on_gc) == 1
    finally:
        while pacing._on_gc in gc.callbacks:
            gc.callbacks.remove(pacing._on_gc)


def test_thread_priority_is_windows_only(monkeypatch):
    monkeypatch.setattr(pacing.sys, "platform", "linux")
    assert pacing.raise_thread_priority() is False


def test_tidy_freezes_what_survives_and_settle_frees_cycles_from_the_show():
    """Soak: a full collection every ~10 min took ~70 ms. Tidying often walks only what is new."""
    import gc

    from sprigcast.core import pacing

    pacing.tidy()
    kept = [[n] for n in range(1000)]
    assert any(o is kept[0] for o in gc.get_objects())
    frozen, _ms = pacing.tidy()
    # the survivors are frozen: later collections skip them. Checked by the objects themselves, not by the
    # freeze count, which also drops whenever an older frozen object (another test's leftover) is freed.
    assert frozen >= 1000
    seen = {id(o) for o in gc.get_objects()}
    assert not any(id(k) in seen for k in kept)
    loop = []
    loop.append(loop)  # a cycle that dies after being frozen
    pacing.tidy()
    ref = __import__("weakref").ref
    class Box:  # noqa: D401
        pass
    box = Box()
    box.me = box
    probe = ref(box)
    pacing.tidy()
    del box
    gc.collect()
    assert probe() is not None  # frozen: the cycle finder doesn't see it
    pacing.settle()
    assert probe() is None  # at rest everything is looked at once
    del kept, loop


def test_the_per_frame_walks_leave_no_reference_cycles():
    """Two nested functions that called themselves left a cycle every frame for the collector to find."""
    from sprigcast.core.scene import (
        Canvas,
        Scene,
        SceneCollection,
        SceneItem,
        SourceConfig,
    )
    from sprigcast.render.engine import _walk_visible

    col = SceneCollection(canvases=[Canvas(id="h", width=64, height=36)],
                          sources=[SourceConfig(id="c", kind="color", name="C")],
                          scenes=[Scene(id="a", name="A", canvas="h", items=[SceneItem(source="c")])],
                          active_scenes={"h": "a"})
    gc.collect()
    gc.set_debug(gc.DEBUG_SAVEALL)
    try:
        visible: set[str] = set()
        for _ in range(50):
            col.part_order()
            _walk_visible(col, {s.id: s for s in col.sources}, visible, col.scene("a"), set(), ("a",))
        gc.collect()
        assert gc.garbage == [] and visible == {"c"}
    finally:
        gc.set_debug(0)
        gc.garbage.clear()


def test_a_cpu_by_thread_line_goes_in_the_log(caplog):
    import threading
    import time as _time

    from sprigcast.core import pacing

    pacing._cpu_watch = None
    assert pacing.watch_cpu() is None  # the first call starts counting
    stop = threading.Event()
    spun = threading.Event()

    def busy():
        end = _time.monotonic() + 0.2
        while _time.monotonic() < end:
            pass
        spun.set()
        stop.wait(5)

    worker = threading.Thread(target=busy, name="sprigcast-busy")
    worker.start()
    spun.wait(5)
    assert pacing.watch_cpu() is None  # not 5 minutes yet
    with caplog.at_level("INFO"):
        line = pacing.watch_cpu(now=0.0)  # asked for: said now
    stop.set()
    worker.join()
    assert line.startswith("CPU by thread:") and "sprigcast-busy" in line and line in caplog.text


def test_the_stall_watch_never_reads_running_threads_stacks(caplog):
    """Printing every thread's stack while Python's lock was held (SPRIGCAST_STALL_DUMPS=1) read frames that were
    going away and killed SprigCast on the PC (2026-11-19 09:52, the old engine, 1 s after a stream started; the
    2026-11-18 12:21 crash was the same). The watch doesn't do it any more, also when the old switch is set."""
    import inspect

    from sprigcast.core import pacing

    with caplog.at_level("WARNING"):
        assert pacing.old_stall_switches({}) == [] and caplog.text == ""
        assert pacing.old_stall_switches({"SPRIGCAST_STALL_DUMPS": "1", "SPRIGCAST_STALL_DUMP_MS": "200"})
    assert "SPRIGCAST_STALL_DUMPS / SPRIGCAST_STALL_DUMP_MS is set but no longer used" in caplog.text
    watch = inspect.getsource(pacing.watch_stalls)
    assert "old_stall_switches()" in watch and "dump_traceback" not in watch and not hasattr(pacing, "_StallDump")
    uses = [line for line in inspect.getsource(pacing).splitlines() if "faulthandler.dump_traceback_later(" in line]
    assert len(uses) == 1 and "exit=True" in uses[0]  # only the exit guard, when SprigCast is ending anyway


def test_only_the_main_thread_frees_what_the_cycle_collector_finds():
    """A collection on another thread used to free a closed page's Qt widgets there, which crashed the test run
    (2026-11-18). Now what it finds waits for the main thread's next collection."""
    import threading

    from sprigcast.core import pacing

    pacing.collect_on_main_thread()

    class Node:
        def __init__(self):
            self.me = self

    def alive():
        return sum(1 for o in gc.get_objects() if type(o) is Node)

    def worker():
        Node()
        gc.collect()  # a collection on this thread finds the cycle but frees nothing

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert alive() == 1 and pacing.deferred_count() >= 1
    gc.collect()
    gc.collect()
    assert alive() == 0 and pacing.deferred_count() == 0


def test_trimming_memory_runs_off_the_window_thread(monkeypatch):
    """Windows walking the app's pages took 60-66 ms on the PC just after start: never on the window's thread."""
    import threading

    from sprigcast.core import pacing

    seen, done = [], threading.Event()
    monkeypatch.setattr(pacing, "trim_working_set", lambda: seen.append(threading.current_thread()) or True)
    pacing.trim_working_set_later(lambda trimmed: (seen.append(trimmed), done.set()))
    assert done.wait(5)
    assert seen[0] is not threading.main_thread() and seen[1] is True


def test_warm_up_keeps_its_imports_aside():
    import gc

    from sprigcast.core import warm

    gc.unfreeze()
    try:
        _keep = [{} for _ in range(100)]
        warm.keep_aside()
        assert gc.get_freeze_count() >= 100
    finally:
        gc.unfreeze()


def test_a_tidy_can_say_what_kinds_of_garbage_it_freed(monkeypatch, caplog):
    import gc
    import logging

    from sprigcast.core import pacing

    monkeypatch.setenv("SPRIGCAST_GC_TYPES", "1")
    monkeypatch.setattr(pacing, "SLOW_GC_MS", -1.0)

    class Knot:
        pass

    for _ in range(50):
        a, b = Knot(), Knot()
        a.other, b.other = b, a
    del a, b
    try:
        with caplog.at_level(logging.INFO, logger="sprigcast.core.pacing"):
            pacing.tidy()
        assert any("Knot" in r.getMessage() for r in caplog.records)
        assert gc.garbage == [] and not gc.get_debug() & gc.DEBUG_SAVEALL
        assert not any(type(o).__name__ == "Knot" for o in gc.get_objects())  # freed, not kept aside
    finally:
        gc.unfreeze()


def test_looking_where_a_thread_is_never_moves_its_objects_to_the_looker():
    """A frame taken from another thread keeps that function's objects alive, and whoever lets the frame go frees
    them, on that thread. The stall watch freed the window's graphics scene that way; Qt couldn't stop the scene's
    timer from there, and its next tick crashed SprigCast (about one start in 40 on GitHub, 2026-11-19/20). The
    looks never hold a frame now: an object made in a function is always freed by the thread that ran it."""
    import threading

    died = []

    class Thing:
        def __del__(self):
            died.append(threading.current_thread().name)

    inside, looked, seen = threading.Event(), threading.Event(), {}

    def work():
        thing = Thing()  # noqa: F841 (it lives as long as this function runs)
        inside.set()
        looked.wait(5)

    def look():
        inside.wait(5)
        seen["stacks"] = pacing.thread_stacks()
        seen["busy"] = pacing.busy_stacks()
        looked.set()

    worker = threading.Thread(target=work, name="worker")
    looker = threading.Thread(target=look, name="looker")
    worker.start(), looker.start()
    worker.join(5), looker.join(5)
    assert died == ["worker"]
    stack = seen["stacks"][worker.ident]
    assert any(name == "work" and file.endswith("test_pacing.py") for file, _line, name in stack)


def test_nothing_takes_another_threads_frame():
    """sys._current_frames hands out frames that keep other threads' objects alive (see above)."""
    from pathlib import Path

    import sprigcast

    users = [str(p) for p in Path(sprigcast.__file__).parent.rglob("*.py")
             if "sys._current_frames()" in p.read_text(encoding="utf-8")]
    assert users == []


def test_a_bloom_switch_holds_collection_and_housekeeping_a_moment(monkeypatch):
    """PC live 2026-11-21: Python's collection (16 ms) and the tidy (23 ms) landed right after a switch."""
    import gc

    from sprigcast.core import pacing

    monkeypatch.setattr(pacing, "SWITCH_QUIET_S", 0.2)
    ran = []
    try:
        pacing.bloom_switched()
        assert not gc.isenabled()
        pacing.housekeeping("tidy", lambda: ran.append(1))
        assert ran == []  # skipped: the next round comes later
        import time

        time.sleep(0.5)
        assert gc.isenabled()
    finally:
        gc.enable()
        pacing._quiet_until, pacing._gc_held = 0.0, False


def test_the_late_frame_line_says_when_the_render_thread_waited_instead_of_worked(monkeypatch):
    """PC 2026-11-21, on a stream: "late frame (24 missed) ... vertical streams and recordings 406.0" while a web
    panel's browser was made on the window's thread. The step did no work for 406 ms: the thread waited. The line
    says so, so the step named isn't taken for the slow one."""
    from sprigcast.render import engine as engine_mod
    from sprigcast.render.engine import Engine

    engine = Engine.__new__(Engine)
    cpu = [10.0]
    monkeypatch.setattr(engine_mod, "time", _clock(time.perf_counter, thread_time=lambda: cpu[0]))
    engine._ran_from = 10.0
    engine._marks = [("start", 0.0), ("sprigs", 0.002), ("vertical streams and recordings", 0.408)]
    cpu[0] = 10.004  # it ran 4 ms of the 408
    line = engine._where()
    assert "vertical streams and recordings 406.0" in line
    assert "this thread ran 4 ms of the 408 and waited the rest" in line
    cpu[0] = 10.400  # a frame that really worked that long says nothing more
    assert "waited" not in engine._where()
    engine._marks = [("start", 0.0), ("sprigs", 0.012)]  # a short frame: nothing
    cpu[0] = 10.0
    assert "waited" not in engine._where()


def test_the_frame_rate_shown_is_the_engines_while_it_carries_the_picture():
    """Live 2026-11-21: "an app asked to go live; the Stream doctor said wait: The preview runs at 42 of 60 fps",
    and the stream report said 54 fps and 86 late ticks at every bloom switch. Those counted the render thread's
    ticks, which only waited for Python's lock while the native engine drew and handed on all 60 frames. While the
    engine carries every picture, the rate shown is its own; with frames passing through Python, the ticks count."""
    from types import SimpleNamespace

    from sprigcast.render.engine import LATE_CARRIED, Engine, engine_rate

    engine = Engine.__new__(Engine)
    engine._native = SimpleNamespace(failed=False, pace=(10.0, 600, 2, 3.5))
    engine._handed = False
    assert engine._engine_pace() == (10.0, 600, 2, 3.5)
    engine._handed = True  # a stream's frames pass through Python: a late tick can cost it frames
    assert engine._engine_pace() is None
    engine._handed, engine._native.failed = False, True
    assert engine._engine_pace() is None
    engine._native = None
    assert engine._engine_pace() is None

    assert engine_rate((11.0, 660, 3, 4.0), (10.0, 600, 2, 3.5)) == (60.0, 4.0, 1)
    assert engine_rate((10.0, 600, 2, 3.5), (10.0, 600, 2, 3.5)) is None  # no check in between
    assert engine_rate((11.0, 660, 3, 4.0), None) is None and engine_rate(None, (10.0, 600, 2, 3.5)) is None
    assert engine_rate((1.0, 60, 0, 4.0), (10.0, 600, 2, 3.5)) is None  # a new engine: its clock started over
    assert "no frame lost" in LATE_CARRIED


def test_no_collection_holds_automatic_collection_and_gives_it_back():
    import gc

    from sprigcast.core import pacing

    assert gc.isenabled()
    with pacing.no_collection():
        assert not gc.isenabled()
        with pacing.no_collection():  # nested: the outer one gives it back
            assert not gc.isenabled()
        assert not gc.isenabled()
    assert gc.isenabled()


def test_a_slow_start_up_step_says_where_it_is_and_a_quick_one_says_nothing():
    """Sim PC row 73: 99 s of making the window with nothing in the log to say where."""
    import time

    from sprigcast.core import pacing

    said = []
    done = pacing.watch_slow_step("making the window", after_s=0.05, every_s=0.05, tell=said.append)

    def slow_part():
        end = time.perf_counter() + 0.4
        while time.perf_counter() < end and len(said) < 2:
            time.sleep(0.01)

    slow_part()
    done()
    assert len(said) >= 2 and said[0].startswith("start-up: still making the window after 0 s; it is at ")
    assert "slow_part" in said[0]
    count = len(said)
    time.sleep(0.15)
    assert len(said) == count  # stopped
    quick = []
    pacing.watch_slow_step("making the window", after_s=5.0, tell=quick.append)()
    time.sleep(0.05)
    assert not quick


def test_only_the_window_thread_collects(monkeypatch):
    """Row 99 (Dew, 2026-11-29): a collection a worker's allocations started crashed start-up. Automatic collection
    is off; the window's thread makes the young collections when they're due."""
    import threading

    monkeypatch.setattr(pacing, "_main_only", False)
    monkeypatch.setattr(pacing, "_quiet_until", 0.0)
    was = gc.isenabled()
    try:
        pacing.collect_only_on_main_thread()
        assert not gc.isenabled()
        junk = [[] for _ in range(gc.get_threshold()[0] + 10)]  # a young generation that's due
        del junk
        from_worker = []
        worker = threading.Thread(target=lambda: from_worker.append(pacing.young_collect()))
        worker.start()
        worker.join()
        assert from_worker == [False]  # never on another thread
        pacing._quiet_until = time.monotonic() + 5  # nor just after a bloom switch
        assert not pacing.young_collect()
        pacing._quiet_until = 0.0
        if gc.get_count()[0] >= gc.get_threshold()[0]:
            assert pacing.young_collect()
        assert not pacing.young_collect()  # not due again yet
        with pacing.no_collection():  # a worker's hold doesn't turn it back on afterwards
            pass
        assert not gc.isenabled()
    finally:
        if was:
            gc.enable()


def test_a_long_freeze_gets_a_report_of_threads_and_where_the_window_was(monkeypatch):
    """Mikedog151's 14 s freeze (build 39): only "SprigCast used 63.4 s of CPU in 19 s" was logged, not by whom."""
    from sprigcast.core import pacing

    monkeypatch.setattr(pacing, "MACHINE", "PC")  # the Windows words; Mac and Linux: test_platform_words

    class Cpu:
        def busiest(self):
            return 97.0, [("SprigCast writer", 180.0), ("MainThread", 95.0), ("sprigcast-render", 0.4)]

    clock = [100.0]
    monkeypatch.setitem(pacing._ui, "clock", lambda: clock[0])
    monkeypatch.setattr(pacing, "memory_pressure", lambda: "; PC memory free 1,456 of 3,952 MB")
    monkeypatch.setattr("sprigcast.tools.cpuwhere.CpuWatch", Cpu)
    stacks = iter(["card.py:186 _refit <- modal.py:32 modal", "card.py:186 _refit <- modal.py:32 modal",
                   "theme.py:40 polish <- card.py:186 _refit"])
    monkeypatch.setattr(pacing, "thread_stacks", lambda: {7: "stack"})
    monkeypatch.setattr(pacing, "_where", lambda stack, depth=12: next(stacks))
    pacing.freeze_begins(99.0, "card.py:186 _refit <- modal.py:32 modal <- main_window.py:913 open_stream_details")
    for step in (0.5, 1.2, 2.4, 3.6):  # looked at once a second, not at every check
        clock[0] = 100.0 + step
        pacing.freeze_look(clock[0], 7)
    record = dict(pacing._freeze)
    line = pacing.freeze_report(4200.0, record)
    assert line.startswith("freeze report: the window didn't answer for 4.2 s; its thread was at card.py:186 _refit "
                           "(3 of 4), theme.py:40 polish (1 of 4) (4 looks of the 4 due")
    assert "SprigCast used 97% of the whole PC's CPU meanwhile" in line
    assert "SprigCast writer 180, MainThread 95" in line and "sprigcast-render" not in line  # under 1% left out
    assert line.endswith("; PC memory free 1,456 of 3,952 MB")
    written = []
    monkeypatch.setattr(pacing.threading, "Thread", lambda target, **kw: type("T", (), {"start": lambda self: target()})())
    monkeypatch.setattr(pacing.log, "info", lambda text, *a: written.append(text))
    pacing.freeze_ends(1500.0)  # short: no report, and the record is cleared
    assert not written and not pacing._freeze
    pacing._freeze.update(record)
    pacing.freeze_ends(4200.0)
    assert written and written[0].startswith("freeze report:")


def test_a_question_waiting_on_the_streamer_is_not_a_stuck_window(monkeypatch):
    """Mikedog151, build 42 (report SC-6WN4A4): "the window has not answered for 91-164 s" while the update
    question waited for his click."""
    from sprigcast.core import pacing

    clock = [100.0]
    monkeypatch.setitem(pacing._ui, "clock", lambda: clock[0])
    monkeypatch.setitem(pacing._ui, "beat", 100.0)
    monkeypatch.setitem(pacing._ui, "ident", 1)
    monkeypatch.setitem(pacing._ui, "where", None)
    monkeypatch.setitem(pacing._ui, "fine", None)
    looked = []
    monkeypatch.setattr(pacing, "thread_stacks", lambda: looked.append(1) or {})
    with pacing.waiting_on_user():
        clock[0] = 200.0
        pacing._check_window(200.0)
        assert not looked and pacing._ui["where"] is None
    assert pacing._ui["beat"] == 200.0 and pacing._ui.get("asking") == 0
    pacing._check_window(200.1)
    assert not looked  # counting starts from the answer, not from before the question


def test_the_engine_reads_the_windows_stack_at_most_once_a_second(monkeypatch):
    """Report SC-6WN4A4: on a PC where every frame ran slow, every frame read every thread's stack."""
    from sprigcast.core import pacing
    from sprigcast.render import engine

    calls = []
    monkeypatch.setattr(pacing, "window_at", lambda: calls.append(1) or "here")
    fake = type("E", (), {})()
    fake._marks = []
    t = [0.0]
    monkeypatch.setattr(engine, "time", _clock(lambda: t[0]))  # the engine's own clock only
    for frame in range(30):
        fake._marks, fake._window_at = [("start", t[0])], ""
        t[0] += engine.SLOW_STEP_S * 2
        engine.Engine._mark(fake, "step")
        t[0] += 1 / 30
    assert 1 <= len(calls) <= 2


def test_a_ui_burst_ends_even_when_the_window_thread_is_starved(monkeypatch):
    """Report SC-6WN4A4: the burst's end timer ran on the window's thread; starved, it never ran, and the 0.1 ms
    hand-over kept starving it (26 s opening Garden Check live on a 4-core PC)."""
    import sys
    import time

    from sprigcast.app import theme

    usual = sys.getswitchinterval()
    monkeypatch.setattr(theme, "BURST_MAX_S", 0.05)
    monkeypatch.setattr(theme, "BURST_HOLD_S", 0.05)
    theme.ui_burst()  # (no Qt event loop runs here: the window's own timer never fires)
    assert sys.getswitchinterval() <= theme.BURST_SWITCH_S
    deadline = time.monotonic() + 3
    while theme.bursting() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not theme.bursting() and sys.getswitchinterval() == usual


BIG_BLOCKS = """
import ctypes, sys
from sprigcast.core import pacing
class Info(ctypes.Structure):
    _fields_ = [(n, ctypes.c_size_t) for n in "arena ordblks smblks hblks hblkhd usmblks fsmblks uordblks fordblks keepcost".split()]
libc = ctypes.CDLL("libc.so.6")
libc.mallinfo2.restype, libc.malloc.restype, libc.free.argtypes = Info, ctypes.c_void_p, [ctypes.c_void_p]
libc.malloc.argtypes = [ctypes.c_size_t]
assert pacing.big_blocks_apart() is (sys.argv[1] == "apart")
libc.free(libc.malloc(8 << 20))  # glibc now takes blocks up to 8 MB from its heaps, unless told not to
before = libc.mallinfo2().hblkhd
libc.malloc(4 << 20)
print("apart" if libc.mallinfo2().hblkhd - before >= 4 << 20 else "together")
"""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="glibc's heaps")
@pytest.mark.parametrize("how", ["apart", "together"])
def test_big_blocks_stay_out_of_glibcs_heaps(how):
    import os
    import subprocess

    env = {**os.environ, "SPRIGCAST_BIG_BLOCKS_TOGETHER": "1" if how == "together" else ""}
    env.pop("MALLOC_MMAP_THRESHOLD_", None)
    said = subprocess.run([sys.executable, "-c", BIG_BLOCKS, how], env=env, capture_output=True, text=True, timeout=60)
    assert said.stdout.strip() == how, said.stderr


def test_big_blocks_are_left_alone_off_linux(monkeypatch):
    from sprigcast.core import pacing

    monkeypatch.setattr(pacing.sys, "platform", "win32")
    assert not pacing.big_blocks_apart({})
    monkeypatch.setattr(pacing.sys, "platform", "linux")
    assert not pacing.big_blocks_apart({"MALLOC_MMAP_THRESHOLD_": "1048576"})  # the user's own setting wins


def test_freed_memory_is_handed_back_only_on_linux(monkeypatch):
    from sprigcast.core import pacing

    monkeypatch.setattr(pacing.sys, "platform", "win32")
    assert pacing.give_back_freed() == 0.0
    monkeypatch.setattr(pacing.sys, "platform", "linux")
    calls = []
    monkeypatch.setattr(pacing, "_trim_libc", [lambda pad: calls.append(pad) or 1])
    assert pacing.give_back_freed() >= 0.0
    assert calls == [0]


def test_a_ui_burst_never_starts_a_thread_of_its_own(monkeypatch):
    """E2-7110 log: starting the burst's end-timer thread made the window thread wait 1.0 s for it to come up.
    One watcher thread, started once, ends every burst."""
    import sys
    import threading
    import time

    from sprigcast.app import theme

    theme.start_burst_guard()
    usual = sys.getswitchinterval()
    monkeypatch.setattr(theme, "BURST_MAX_S", 0.05)
    monkeypatch.setattr(theme, "BURST_HOLD_S", 0.05)
    started = []
    real_start = threading.Thread.start
    monkeypatch.setattr(threading.Thread, "start", lambda self: started.append(self) or real_start(self))
    for _ in range(3):
        theme.ui_burst()
        deadline = time.monotonic() + 3
        while theme.bursting() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not theme.bursting() and sys.getswitchinterval() == usual
    assert started == []


def test_slow_tidies_are_said_once_every_ten_minutes_with_a_count(monkeypatch, caplog):
    """Owner, build 19: 653 "tidy took" lines, and pacing wrote 46% of the log."""
    import logging

    from sprigcast.core import pacing

    monkeypatch.setattr(pacing, "_tidy_said", (float("-inf"), 0, 0.0))
    with caplog.at_level(logging.INFO, logger="sprigcast.core.pacing"):
        said = [pacing._say_tidy(ms, now=t) for t, ms in ((0, 20), (10, 22), (20, 31), (700, 19), (710, 90))]
    assert said == [True, False, False, True, True]  # 90 ms is far slower than usual: said at once
    lines = [r.getMessage() for r in caplog.records]
    assert "2 more over 15 ms since the last line, the longest 31 ms" in lines[1]


def test_the_tidys_count_never_breaks_a_tuple_another_thread_is_making():
    """The 24/7 Mac, 0.7 build 8: a Chat Walkers frame failed with "SystemError: tupleobject.c:909: bad argument to
    internal function". The tidy's list of every object held a tuple the render thread was still making."""
    import threading

    stop, broke = threading.Event(), []

    def make():
        while not stop.is_set():
            try:
                tuple(i for i in range(37))
            except SystemError as exc:
                broke.append(str(exc))
                return

    before = sys.getswitchinterval()
    sys.setswitchinterval(1e-5)
    worker = threading.Thread(target=make, daemon=True)
    try:
        worker.start()
        end = time.monotonic() + 3
        looks = 0
        while time.monotonic() < end and not broke:
            assert tuple in pacing.kinds_now()
            looks += 1
    finally:
        sys.setswitchinterval(before)
        stop.set()
        worker.join(5)
    assert not broke and looks > 3
