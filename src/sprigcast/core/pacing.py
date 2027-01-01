"""Keep the render thread on time: Python's garbage collector and Windows' thread scheduling.

A 23-minute stress test (2026-11-15) logged a late frame every ~2 minutes where one step of an
ordinary frame suddenly took 50-135 ms, plus a few where the render thread woke 34-66 ms late with
nothing to do. Both fit Python's full garbage collection: it walks every object the app holds while
holding Python's lock, so whichever thread triggers it stalls and every other thread waits for the lock.

- tame_gc(): after start-up, collect once and freeze what's left (fonts, Qt wrappers, the scene
  collection, imported modules). Frozen objects are skipped by every later collection, so a full one
  only walks what was made since, a small fraction of the heap. Young collections run less often too.
- watch_gc(): log any collection that took 15 ms or more, and remember the latest one so the
  late-frame log line can say when a collection was to blame.
- raise_thread_priority(): the render thread asks Windows to run it ahead of the app's other threads
  when it wakes (it sleeps most of each frame, so this takes almost nothing from anyone).
"""

from __future__ import annotations

from sprigcast.core.systems import MACHINE

import contextlib
import gc
import itertools
import logging
import os
import re
import sys
import threading
import time

log = logging.getLogger(__name__)

SLOW_GC_MS = 15.0
GEN0_THRESHOLD = 7000  # Python's default is 700: young collections 10x less often, each still tiny

_started: float | None = None
last_pause: tuple[float, float, int] = (0.0, 0.0, 0)  # (ended at perf_counter, ms, generation)
_logged_at = 0.0


def _on_gc(phase: str, info: dict) -> None:
    global _started, last_pause, _logged_at
    now = time.perf_counter()
    if phase == "start":
        _started = now
        return
    if _started is None:
        return
    ms = 1000 * (now - _started)
    _started = None
    if ms < SLOW_GC_MS:
        return
    last_pause = (now, ms, info.get("generation", -1))
    if now - _logged_at >= 10.0:
        _logged_at = now
        log.info("python cleanup (generation %d) took %.1f ms, %d objects freed",
                 info.get("generation", -1), ms, info.get("collected", 0))


# Cleanup on the window's thread only ------------------------------------------------------------------------------
# A collection runs on whichever thread happens to allocate. When one on a stream, encoder or render thread finds
# Qt objects in a reference cycle (a closed page's widgets), PySide defers deleting them to the main thread, and
# for some of them it then called a null deleter: the test suite crashed that way every full run (2026-11-18,
# a hotkeys page's widgets freed on a stream link's thread), and the app could too. A collection on another
# thread now frees nothing (DEBUG_SAVEALL): what it finds is handed to the main thread, which lets go of it
# when it next collects, and it is freed there.

_main_ident = threading.main_thread().ident
_deferred: list[list] = []  # garbage found by other threads' collections, held until the main thread collects
_debug_before = 0


def _cleanup_on_main(phase: str, info: dict) -> None:
    global _debug_before
    if threading.get_ident() == _main_ident:
        if phase == "start" and _deferred:
            _deferred.clear()  # unreachable again: this collection (or the next older one) frees it here
        return
    if phase == "start":
        _debug_before = gc.get_debug()
        gc.set_debug(_debug_before | gc.DEBUG_SAVEALL)
        return
    gc.set_debug(_debug_before)
    if gc.garbage:
        _deferred.append(gc.garbage[:])
        gc.garbage.clear()


# The window's thread is the only one that collects at all ---------------------------------------------------------
# Finding cycles walks every young object, PySide's wrappers too, through their C++ side. Started on a worker by its
# allocations (the keyring import, 0.1 s after the window was up) while the window's thread was building widgets, it
# read one half-made and crashed: 5 of 180 starts on the cloud test PC (Dew, row 99, 2026-11-29). So Python never
# collects by itself: the window's thread does a young collection when one is due (ui_beat, every 100 ms) and the
# rest stays as it was (tame_gc after start-up, tidy every 10 s), all on the window's thread.

_main_only = False


def collect_only_on_main_thread() -> None:
    """Turn Python's automatic collection off for good; young_collect() on the window's thread stands in for it.
    Call first thing at start-up, before any worker thread starts."""
    global _main_only
    _main_only = True
    gc.disable()


def young_collect() -> bool:
    """On the window's thread: the young collection Python would have made by itself, when it's due. Not in the
    quiet after a bloom switch. Returns whether it collected."""
    if not _main_only or threading.get_ident() != _main_ident or time.monotonic() < _quiet_until:
        return False
    if gc.get_count()[0] < gc.get_threshold()[0]:
        return False
    gc.collect(0)
    return True


def collect_on_main_thread() -> None:
    """Only the main thread frees what Python's cycle collector finds (see above). Call once, at start-up."""
    if _cleanup_on_main not in gc.callbacks:
        gc.callbacks.insert(0, _cleanup_on_main)


def deferred_count() -> int:
    """Objects other threads' collections found that the main thread hasn't let go of yet (tests)."""
    return sum(len(batch) for batch in _deferred)


@contextlib.contextmanager
def no_collection():
    """No automatic collection while this runs. For a worker thread about to make a lot of objects (importing
    modules): a collection started there saves what it finds for the main thread, but still runs finalizers and
    weak reference callbacks on the worker, and the packaged Linux build crashed in one 20 s after start
    (sim PC, test build 16, 2026-11-28). The main thread's tidy collects soon after."""
    global _gc_held
    held = gc.isenabled() and not _gc_held
    if held:
        gc.disable()
    try:
        yield
    finally:
        if held and not _gc_held:  # (a bloom switch that began meanwhile lets it go itself)
            gc.enable()


def watch_gc() -> None:
    if _on_gc not in gc.callbacks:
        gc.callbacks.append(_on_gc)


def pause_since(t: float) -> str:
    """" python cleanup N ms" when a slow collection ended after perf_counter time `t`, else ""."""
    ended, ms, _gen = last_pause
    return f"; python cleanup {ms:.0f} ms" if ended >= t else ""


def tame_gc() -> None:
    """Collect the young objects, freeze everything start-up made, and run young collections less often.

    Young only: a full collection here walked every object start-up made, and held the window 44-63 ms on the PC
    just after start (2026-11-18). Start-up's own old objects are almost all kept for the whole session; any cycle
    among them is freed by settle() at rest."""
    began = time.perf_counter()
    gc.collect(1)
    gc.freeze()
    _gen0, gen1, gen2 = gc.get_threshold()
    gc.set_threshold(GEN0_THRESHOLD, gen1, gen2)
    log.info("python cleanup: froze %d start-up objects in %.0f ms", gc.get_freeze_count(),
             1000 * (time.perf_counter() - began))


# Each tidy walks what was made since the last one, and frees what of it is garbage. Every 5 minutes that was 15-73
# ms on the user's PC (2026-11-15); every minute, a fifth of that, until Move transitions: each left garbage that
# lived past the young collections, and the minute's tidy freed 55-68 thousand objects in 65-72 ms, holding the
# render thread 100-113 ms (PC Move soak, 2026-11-18). Every 10 seconds it is a sixth of that, inside a frame's
# idle time. SPRIGCAST_GC_TYPES=1 logs what kinds of objects each slow tidy freed, to find where they come from.
TIDY_EVERY_MS = 10_000
MINUTE_MS = 60_000  # the rest of the housekeeping (threads, memory, CPU)


# A window still open is never put aside: once frozen, its own reference cycles (most have some: a page and its rows
# hold each other) were never found again after it closed, so each Plugin Store opened for over 10 s kept 1.4 MB,
# each Voices 0.8 MB, until SprigCast was minimized (Hemlock 2026-12-25). Left open longer than HOLD_MOST_S, it is
# put aside after all, so a window open for a whole stream doesn't make every tidy longer.
HOLD_MOST_S = 600.0
_window_open = [lambda: False]  # main_window sets it: a pop-up is up right now
_held_since = [0.0]  # when tidy first found one open, 0 while none is


def set_window_open(check) -> None:
    _window_open[0] = check


def _may_put_aside(now: float | None = None) -> bool:
    now = time.monotonic() if now is None else now
    if not _window_open[0]():
        _held_since[0] = 0.0
        return True
    _held_since[0] = _held_since[0] or now
    return now - _held_since[0] >= HOLD_MOST_S


def tidy() -> tuple[int, float]:
    """Collect what was made since the last tidy, then freeze the survivors. Returns (frozen, ms).

    The 2-hour soak had a full collection every ~10 minutes at ~70 ms: everything made after start-up
    (chat, encoders, plugins, libraries loaded on first use) was walked each time, and the frame that
    ran into it was late. Collecting every few minutes walks only what is new, a few ms, and once frozen
    those objects are skipped by every later collection. Freezing only skips the cycle finder: objects
    that die later are still freed as usual, unless they are in a reference cycle, and settle() takes
    care of those when the show ends."""
    import os

    kinds = os.environ.get("SPRIGCAST_GC_TYPES")
    if kinds:
        before = gc.get_debug()
        gc.set_debug(before | gc.DEBUG_SAVEALL)
    began = time.perf_counter()
    gc.collect()
    ms = 1000 * (time.perf_counter() - began)
    freed = ""
    if kinds:
        gc.set_debug(before)
        from collections import Counter

        counts = Counter(type(o).__qualname__ for o in gc.garbage)
        gc.garbage.clear()
        gc.collect()  # saved, not freed: now freed for real (never frozen)
        if ms >= SLOW_GC_MS:
            freed = "; freed " + ", ".join(f"{n} {kind}" for kind, n in counts.most_common(12))
    if _may_put_aside():
        _note_kept(kinds_now())
        gc.freeze()
    if ms >= SLOW_GC_MS:
        _say_tidy(ms, freed)
    return gc.get_freeze_count(), ms


# One "tidy took" line every TIDY_SAY_S at most, with how many slow ones came between: on the owner's PC they were
# 653 of the log's lines (build 19), and pacing wrote 46% of the log. A tidy far slower than usual is still said.
TIDY_SAY_S = 600.0
_tidy_said = (float("-inf"), 0, 0.0)  # (when, slow tidies since, the longest of them in ms)


def _say_tidy(ms: float, freed: str = "", now: float | None = None) -> bool:
    global _tidy_said
    now = time.monotonic() if now is None else now
    at, count, longest = _tidy_said
    count, longest = count + 1, max(longest, ms)
    if now - at < TIDY_SAY_S and ms < 4 * SLOW_GC_MS and not freed:
        _tidy_said = (at, count, longest)
        return False
    between = f"; {count - 1} more over {SLOW_GC_MS:.0f} ms since the last line, the longest {longest:.0f} ms" \
        if count > 1 else ""
    log.info("python tidy took %.0f ms (%d objects kept aside)%s%s", ms, gc.get_freeze_count(), between, freed)
    _tidy_said = (now, 0, 0.0)
    return True


# What each tidy puts aside, added up for an hour, and how much the pile grew: the owner's PC (build 19) kept 499,000
# objects aside after 8 hours, its tidy slowing from 17 to 38 ms and its memory 20 MB an hour higher, with nothing
# to say which kind piled up. Frozen objects that die are still freed, so the hour's growth over what went aside
# says how much stayed.
KEPT_EVERY_S = 3600.0
KEPT_SAY_AT = 20_000  # written once the pile grew by this many since the last line, however long that took
_kept_kinds: dict = {}
_kept_since: tuple[float, int] | None = None


def kinds_now() -> list[type]:
    """The type of every object Python's collector follows now (those kept aside aren't). In one step of C, so no
    other thread runs while they're listed: gc.get_objects() also hands out tuples another thread is still making,
    and holding one makes that thread's tuple(...) fail with "SystemError: tupleobject.c:909: bad argument to
    internal function" (Chat Walkers on the 24/7 Mac, 0.7 build 8; the tidy looks every 10 s)."""
    return list(map(type, itertools.chain.from_iterable(map(gc.get_objects, (None,)))))


def _note_kept(kinds: list[type], now: float | None = None) -> str | None:
    """Count the kinds of the objects about to be frozen; once an hour, log what piled up. Returns the line."""
    global _kept_since
    now = time.monotonic() if now is None else now
    # Counted in C (Counter's own loop): a Python loop over every object held the window 427 ms at rest after a
    # python cleanup on the PC (Dew, build 16 trial 4: pacing._note_kept <- tidy <- housekeeping)
    from collections import Counter

    for kind, n in Counter(kinds).items():
        _kept_kinds[kind] = _kept_kinds.get(kind, 0) + n
    count = gc.get_freeze_count()
    if _kept_since is None:
        _kept_since = (now, count)
        return None
    began, was = _kept_since
    if now - began < KEPT_EVERY_S:
        return None
    grew = count - was
    if 0 < grew < KEPT_SAY_AT:
        return None  # counted on: a slow pile is said once it's this big (24/7 show, build 5: 71,000 in 19 hours, unsaid)
    went = sum(_kept_kinds.values())
    top = sorted(_kept_kinds.items(), key=lambda kv: -kv[1])[:6]
    _kept_kinds.clear()
    _kept_since = (now, count)
    if grew < KEPT_SAY_AT:
        return None
    line = (f"python objects kept aside grew {grew:,} in {(now - began) / 60:.0f} min to {count:,}; "
            f"{went:,} went aside, most of them " + ", ".join(f"{k.__name__} {n:,}" for k, n in top))
    log.info("%s", line)
    return line


# The minute's housekeeping (tidy, the thread count, the memory line) runs on the window's thread and holds
# Python's lock while it works. On the PC (2026-11-17) frames 20 and 18 ms late landed on it, always at the same
# second of the minute. Each piece now starts right after the render thread finishes a frame, so it uses the
# frame's idle time, and the pieces run seconds apart rather than back to back.
_frame_done = None  # threading.Event the render thread sets after each frame
_frame_at = 0.0  # perf_counter time of the last frame
# Wait at most this for the frame in progress: one frame at 60 fps and a little. It was 50 ms, and the wait is on
# the window's thread: when the frame's end didn't come in time (the new engine's render tick, a busy moment), the
# window stood still the whole 50 ms and then did its work on top (71 ms as Settings opened, PC 2026-11-19).
FRAME_WAIT_S = 0.02
HOUSEKEEPING_SLOW_MS = 50.0  # three frames at 60 fps: 16 ms wrote "tidy took" 918 times in a day (Dew, build 16)
_housekeeping_logged = float("-inf")


def frame_ended() -> None:
    """The render thread finished a frame (cheap: called every frame)."""
    global _frame_done, _frame_at
    if _frame_done is None:
        import threading

        _frame_done = threading.Event()
    _frame_at = time.perf_counter()
    _frame_done.set()


def at_frame_end(wait_s: float = FRAME_WAIT_S) -> None:
    """Wait (briefly) for the render thread to finish the frame it's on, so work that holds Python's lock starts
    with a whole frame's idle time ahead of it. Returns at once when nothing is rendering."""
    done = _frame_done
    if done is None or time.perf_counter() - _frame_at > 1.0:
        return
    done.clear()
    done.wait(wait_s)


SWITCH_QUIET_S = 3.0  # after a bloom switch, no collection and no housekeeping this long
_quiet_until = 0.0
_gc_held = False


def bloom_switched() -> None:
    """A bloom switch is starting: Python's automatic collection and the housekeeping wait SWITCH_QUIET_S, so they
    don't land in the frames that switch (PC live 2026-11-21: gen 2 16 ms + tidy 23 ms right after a switch)."""
    global _quiet_until, _gc_held
    _quiet_until = time.monotonic() + SWITCH_QUIET_S
    _memory_after_switch(_quiet_until - SWITCH_QUIET_S)
    if not _gc_held and gc.isenabled():
        gc.disable()
        _gc_held = True
        threading.Timer(SWITCH_QUIET_S, _let_gc_go).start()


def _memory_after_switch(now: float) -> None:
    """A memory line and map are due MEMORY_AFTER_SWITCH_S after this switch (watch_memory), unless one was
    written for a switch MEMORY_SWITCH_EVERY_S ago or less."""
    global _memory_switch_due, _memory_switch_said
    if now - _memory_switch_said >= MEMORY_SWITCH_EVERY_S:
        _memory_switch_said = now
        _memory_switch_due = now + MEMORY_AFTER_SWITCH_S


def _let_gc_go() -> None:
    global _gc_held
    if time.monotonic() < _quiet_until - 0.05:  # switched again meanwhile: wait for that one too
        threading.Timer(_quiet_until - time.monotonic(), _let_gc_go).start()
        return
    _gc_held = False
    gc.enable()


def housekeeping(name: str, work) -> None:
    """Run one piece of the minute's housekeeping at a frame's end; log it when it held things up. Right after a
    bloom switch it waits for that to settle first (bloom_switched)."""
    wait = _quiet_until - time.monotonic()
    if wait > 0:
        return  # skipped, never waited for on the window: the next round comes in seconds
    at_frame_end()
    began = time.perf_counter()
    work()
    global _housekeeping_logged
    ms = 1000 * (time.perf_counter() - began)
    if ms >= HOUSEKEEPING_SLOW_MS and began - _housekeeping_logged >= 60.0:
        _housekeeping_logged = began
        log.info("housekeeping: %s took %.1f ms", name, ms)


# Where threads are, without ever holding one of their frames. A frame object taken from another thread
# (sys._current_frames) keeps that function's local objects alive: when the function returns while the frame is
# still held, they are freed by whoever lets the frame go, on that thread. The stall watch held the window's
# frame inside theme._shadow_picture, so its graphics scene was freed on the watch's thread, where Qt can't stop
# the scene's 2-second timer; the timer's tick then went to the freed object: the "access violation" about one
# start in 40 had on GitHub, 2 s after the card shadow was warmed (2026-11-19/20), and a risk for any Qt object a
# busy function of the window's holds. Python's fault handler writes the same lines while this thread holds
# Python's lock, straight from the interpreter's own records: no frame objects, nothing kept alive.
_stack_file = None
_stack_lock = threading.Lock()


_STACK_HEAD = re.compile(r"(?:Current thread|Thread) 0x([0-9a-fA-F]+)")
_STACK_LINE = re.compile(r'\s+File "(.*)", line (\d+) in (.*)$')


def thread_stacks() -> dict[int, list[tuple[str, int, str]]]:
    """Thread ident -> [(file, line, function), ...], innermost first, for every Python thread."""
    import faulthandler
    import tempfile

    global _stack_file
    with _stack_lock:
        try:
            if _stack_file is None:
                _stack_file = tempfile.TemporaryFile()  # noqa: SIM115 (kept open for the whole run)
            _stack_file.seek(0)
            _stack_file.truncate()
            faulthandler.dump_traceback(_stack_file, all_threads=True)
            _stack_file.seek(0)
            text = _stack_file.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001 - no temp folder, a closed file: nothing to say then
            return {}
    stacks: dict[int, list[tuple[str, int, str]]] = {}
    current: list[tuple[str, int, str]] | None = None
    head_re, at_re = _STACK_HEAD, _STACK_LINE
    for line in text.splitlines():
        head = head_re.match(line)
        if head:
            current = stacks.setdefault(int(head.group(1), 16), [])
            continue
        at = at_re.match(line)
        if at and current is not None:
            current.append((at.group(1), int(at.group(2)), at.group(3)))
    mine = stacks.get(threading.get_ident())
    if mine and mine[0][2] == "thread_stacks":
        del mine[0]  # (the asking thread: not this function itself)
    return stacks


def _told(stack, depth: int) -> str:
    import os

    return " <- ".join(f"{os.path.basename(file)}:{line} {name}" for file, line, name in stack[:depth])


def window_at() -> str:
    """Where the window's thread is right now (its three innermost lines), or "" when unknown."""
    ident = _ui.get("ident")
    return _told(thread_stacks().get(ident, []), 3) if ident is not None else ""


def watch_slow_step(what: str, after_s: float = 5.0, every_s: float = 10.0, tell=None):
    """Say where the calling thread is while one long step of it runs: a line after `after_s` and then every
    `every_s` until the returned function is called. For start-up steps before the window exists, which the stall
    watch can't see (it beats from the window): 99 s went into making the window on a test PC with nothing in the
    log to say where (sim PC row 73, 2026-11-28). Costs nothing when the step is quick."""
    ident, began, done = threading.get_ident(), time.perf_counter(), threading.Event()
    tell = tell or (lambda line: log.info("%s", line))

    def run() -> None:
        wait = after_s
        while not done.wait(wait):
            wait = every_s
            at = _told(thread_stacks().get(ident, []), 10)
            tell(f"start-up: still {what} after {time.perf_counter() - began:.0f} s; it is at {at or 'unknown'}")

    threading.Thread(target=run, name="sprigcast-slow-step", daemon=True).start()
    return done.set


THREADS_MOVED = 20  # log the thread count when it moved this much since the last line
THREADS_EVERY_S = 600.0  # and every 10 minutes anyway
_threads_logged: tuple[float, int] | None = None


def thread_census() -> tuple[int, dict[str, int]]:
    """(threads in the whole process, Python threads by kind). Kinds drop the numbers and ids at the end of
    a name ("sprigcast-work_2" and "camera-cam1" count as "sprigcast-work" and "camera"). The rest of the
    process's threads are native: Qt, FFmpeg's codec threads, drivers, Windows' audio."""
    import re
    import threading

    kinds: dict[str, int] = {}
    for thread in threading.enumerate():
        kind = re.sub(r"([-_ ][^-_ ]*\d[^-_ ]*)+$", "", thread.name) or thread.name
        kind = re.sub(r"-[a-z0-9]{6,}$", "", kind)
        kinds[kind] = kinds.get(kind, 0) + 1
    total = sum(kinds.values())
    counted = _windows_thread_count() if sys.platform == "win32" else None
    if counted:
        return counted, kinds
    try:
        import psutil

        total = psutil.Process().num_threads()
    except Exception:
        pass
    return total, kinds


def _windows_thread_count() -> int | None:
    """This process's threads, counted from a snapshot of the PC's threads, or None when Windows won't say.

    psutil's count asks Windows for every process and thread on the PC in one call and keeps Python's lock while
    it waits. On a worker that still stopped every Python thread: a hitch on the same second of each minute, 0.15
    to 1.6 s on the user's PC at 91-98% CPU, before any camera was open (build 34 log, 2026-12-02). Each call here
    lets go of Python's lock while Windows works, so the window, the render pacing and the sound carry on."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ThreadID", wintypes.DWORD),
                    ("th32OwnerProcessID", wintypes.DWORD), ("tpBasePri", wintypes.LONG),
                    ("tpDeltaPri", wintypes.LONG), ("dwFlags", wintypes.DWORD)]

    try:
        k32 = ctypes.WinDLL("kernel32")
        k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k32.Thread32First.argtypes = k32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        snapshot = k32.CreateToolhelp32Snapshot(0x00000004, 0)  # TH32CS_SNAPTHREAD
        if not snapshot or snapshot == wintypes.HANDLE(-1).value:
            return None
        try:
            me, count = os.getpid(), 0
            entry = Entry(dwSize=ctypes.sizeof(Entry))
            more = k32.Thread32First(snapshot, ctypes.byref(entry))
            while more:
                if entry.th32OwnerProcessID == me:
                    count += 1
                more = k32.Thread32Next(snapshot, ctypes.byref(entry))
            return count or None
        finally:
            k32.CloseHandle(snapshot)
    except (OSError, AttributeError):
        return None


def watch_threads(now: float | None = None) -> str | None:
    """Once a minute: log the threads when their number moved a lot (or every 10 minutes). Returns the line."""
    global _threads_logged
    now = time.monotonic() if now is None else now
    total, kinds = thread_census()
    if _threads_logged is not None:
        at, logged = _threads_logged
        if abs(total - logged) < THREADS_MOVED and now - at < THREADS_EVERY_S:
            return None
    _threads_logged = (now, total)
    python = sum(kinds.values())
    top = ", ".join(f"{k} {n}" for k, n in sorted(kinds.items(), key=lambda kv: (-kv[1], kv[0]))[:8])
    line = f"threads {total} (python {python}: {top}; native {max(0, total - python)})"
    log.info(line)

    def name_them():  # whose the native ones are, from a thread of its own (it looks at each thread)
        native = native_threads()
        if native:
            log.info("native threads by who started them: %s", native)

    threading.Thread(target=name_them, name="sprigcast-thread-names", daemon=True).start()
    return line


_faults_then: tuple[float, int] | None = None


def page_faults() -> int | None:
    """Page faults since the process started: Windows from psutil, a Mac and Linux from getrusage."""
    try:
        if sys.platform == "win32":
            import psutil

            return int(psutil.Process().memory_info().num_page_faults)
        import resource

        used = resource.getrusage(resource.RUSAGE_SELF)
        return int(used.ru_minflt + used.ru_majflt)
    except Exception:  # noqa: BLE001 (only a log line)
        return None


FAULTS_SAY = 5000  # page faults a second worth a line each minute
FAULTS_QUIET_S = 600.0  # fewer: a line this often
_faults_said: float | None = None


def watch_faults(now: float | None = None) -> str | None:
    """Once a minute: the whole process's page faults a second. The camera's minute line had the only reading, so
    with the camera hidden there was none (user's PC, build 36: 23-26k a second idle and live). On a Mac and Linux
    it's the minor and major faults together (getrusage), so the three can be compared (Mac build 38 had no line)."""
    global _faults_then
    count = page_faults()
    if count is None:
        return None
    now = time.monotonic() if now is None else now
    then, _faults_then = _faults_then, (now, count)
    if then is None or now - then[0] <= 0:
        return None
    rate = (count - then[1]) / (now - then[0])
    line = f"page faults: {rate:,.0f} a second over the last {now - then[0]:.0f} s"
    global _faults_said
    # Said when it's many, else every FAULTS_QUIET_S: once a minute wrote 2,396 lines of 500-1k (Dew 2026-12-12)
    if rate >= FAULTS_SAY or _faults_said is None or now - _faults_said >= FAULTS_QUIET_S:
        _faults_said = now
        log.info(line)
    return line


_native_labels: dict[int, str] = {}


def native_threads(top: int = 10) -> str:
    """The threads that aren't Python's, counted by their own name (sprigcore names its threads) or, on Windows, the
    library they were started in: "nvwgf2umx.dll 20, ntdll.dll 18, SprigCast engine frames 1, ...". The light-PC
    test (2026-11-19) saw "native 88" and couldn't say whose. Empty when it can't be read."""
    import re

    try:
        from sprigcast.tools.cpuwhere import CpuWatch, native_thread_label

        ours = {t.native_id for t in threading.enumerate()}
        ids = [tid for tid in CpuWatch._times() if tid not in ours]
        counts: dict[str, int] = {}
        for tid in ids:
            if tid not in _native_labels:
                _native_labels[tid] = (native_thread_label(tid) or "unknown").removeprefix("threads started in ")
            kind = re.sub(r"([-_ #][^-_ #]*\d[^-_ #]*)+$", "", _native_labels[tid]) or _native_labels[tid]
            counts[kind] = counts.get(kind, 0) + 1
        for tid in [t for t in _native_labels if t not in set(ids)]:
            del _native_labels[tid]  # thread ids get reused
        return ", ".join(f"{k} {n}" for k, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top])
    except Exception:  # noqa: BLE001 (a diagnostic: never in the way)
        return ""


CPU_EVERY_S = 300.0  # a CPU-by-thread line this often (watch_cpu)
POOL_LOOK_AT = 10.0  # Windows' thread pool this busy (% of a core): the line after says which libraries it ran in
_cpu_watch = None


def watch_cpu(now: float | None = None) -> str | None:
    """Every 5 minutes: which threads used the CPU since the last line, in % of one core, busiest first
    (tools/cpuwhere.py: Python threads by name, native ones by their own name or the library they started
    in). PC tests read it from the log instead of running a separate tool. Returns the line."""
    global _cpu_watch
    from sprigcast.tools.cpuwhere import CpuWatch

    if _cpu_watch is None:
        _cpu_watch = CpuWatch()
        return None
    if time.monotonic() - _cpu_watch._at < CPU_EVERY_S and now is None:
        return None
    whole, threads = _cpu_watch.busiest()
    _cpu_watch.restart()
    top = ", ".join(f"{name} {share:.1f}" for name, share in threads[:12] if share >= 0.1)
    line = f"CPU by thread: {whole:.1f}% of the whole CPU; in % of one core: {top or 'idle'}"
    log.info(line)
    from sprigcast.tools.cpuwhere import POOL_LABEL

    pool = sum(share for name, share in threads if name.startswith(POOL_LABEL))
    tids = list(getattr(_cpu_watch, "pool_busiest", []))
    if pool >= POOL_LOOK_AT and tids and not os.environ.get("SPRIGCAST_NO_POOL_SAMPLES"):
        def look():
            from sprigcast.tools.cpuwhere import sample_modules

            try:
                where = sample_modules(tids)
            except Exception as exc:  # noqa: BLE001 (a diagnostic: never in the way)
                log.debug("thread pool look: %s", exc)
                return
            if where:
                log.info("Windows' thread pool (%.0f%% of a core) was running in: %s", pool,
                         ", ".join(f"{name} {share:.0f}%" for name, share in where[:6]))

        threading.Thread(target=look, name="sprigcast-pool-look", daemon=True).start()
    return line


MEMORY_EVERY_S = 600.0  # a memory line this often, so a slow climb shows where it went (not only at stops)
MEMORY_CLIMBED_MB = 100.0  # ...and, while live, the map once memory climbed this much since the last map (a slow climb)
MEMORY_MAP_LIVE_S = 6 * 3600.0  # ...and this long after the last map: the Mac's 24/7 (build 8) rose 5 MB an hour, too slow for one
MEMORY_GREW_MB = 200.0  # ...and as soon as it has grown this much since the last line (a fast climb, while it climbs)
MEMORY_AFTER_SWITCH_S = 20.0  # ...and this long after a bloom switch (its sources are open by then)
MEMORY_SWITCH_EVERY_S = 120.0  # (a switch's line at most this often: a show switches blooms all the time)
_memory_logged: float | None = None
_memory_was = 0.0  # MB committed at the last line
_memory_switch_due: float | None = None
_memory_switch_said = float("-inf")


def _committed_mb() -> float:
    try:
        import psutil

        info = psutil.Process().memory_info()
        return float(getattr(info, "private", None) or info.rss) / 1e6
    except Exception:  # noqa: BLE001
        return 0.0


# Live or recording (the window sets it every 2 s). The 10-minute memory line then leaves out its walks (memory map,
# helpers' lines) unless memory grew: on the owner's PC every late-tick bump while live (6 of them, 14 ticks, build
# 19) came in the same 5 s as a "memory now" + "memory map" pair.
SHOW_ON = False
_map_was = 0.0  # what was committed at the last memory map
_map_at: float | None = None  # and when that was


def watch_memory(now: float | None = None) -> str | None:
    """Every 10 minutes: one memory line, with what Python keeps aside (frozen objects are only looked
    through again at rest; a climb there is cycles left behind since). Sooner when memory grew MEMORY_GREW_MB since
    the last line, and once after a bloom switch: the PC's Gameplay bloom (2026-11-21) grew 1.1 GB in 9 minutes
    with no line or map in between to say where. Returns the line."""
    global _memory_logged, _memory_was, _memory_switch_due, _map_was, _map_at
    now = time.monotonic() if now is None else now
    reason = ""
    if _memory_logged is not None and now - _memory_logged < MEMORY_EVERY_S:
        have = _committed_mb()
        if _memory_was and have - _memory_was >= MEMORY_GREW_MB:
            reason = f"grew {have - _memory_was:.0f} MB in {now - _memory_logged:.0f} s"
        elif _memory_switch_due is not None and now >= _memory_switch_due:
            reason = "after a bloom switch"
        else:
            return None
    _memory_switch_due = None
    _memory_logged = now
    _memory_was = _committed_mb()
    line = f"memory now{f' ({reason})' if reason else ''}: {memory_line()}; kept aside {gc.get_freeze_count():,}"
    log.info(line)
    traced = python_memory_growth()
    if traced:
        log.info("%s", traced)
    from sprigcast.core.memory_map import MAP_GAP_S, _weak_pc, log_memory_map

    if SHOW_ON and not reason.startswith("grew"):
        # The walks wait for the next line after the show, or for memory that grew. Slowly counts too: the 24/7 show
        # (build 5) went from 635 to 1,050 MB in 19 hours without one map to say what grew.
        _map_was = _map_was or _memory_was  # (live since it opened: counted from its first line)
        _map_at = now if _map_at is None else _map_at
        climbed = _memory_was - _map_was
        if (climbed >= MEMORY_CLIMBED_MB or now - _map_at >= MEMORY_MAP_LIVE_S) and not _weak_pc():
            log_memory_map(f"climbed {climbed:.0f} MB since the last map" if climbed >= MEMORY_CLIMBED_MB else
                           f"{climbed:+.0f} MB in the {(now - _map_at) / 3600:.0f} hours since the last map")
            _map_was, _map_at = _memory_was, now
        return line
    _map_was, _map_at = _memory_was, now
    log_memory_map(reason, gap_s=MAP_GAP_S)  # and what holds the committed memory, from a thread of its own
    log_helper_memory(reason)
    return line


# SPRIGCAST_TRACE_MEMORY=1 (a test PC only: it slows every allocation a little): Python counts what it allocates
# (numpy pictures too), and each memory line says how much that is and where it grew since the last one. Build 44
# on the PC (2026-12-05): 50 switches between two blooms left the heaps 90 MB bigger with no way to tell whether
# Python or the engine kept it.
TRACE_TOP = 10
_trace_before = None


def start_memory_trace() -> bool:
    """At start-up: begin tracing Python's allocations when SPRIGCAST_TRACE_MEMORY is set."""
    import os
    import tracemalloc

    if not os.environ.get("SPRIGCAST_TRACE_MEMORY") or tracemalloc.is_tracing():
        return False
    tracemalloc.start(int(os.environ.get("SPRIGCAST_TRACE_FRAMES") or 1))
    log.info("memory trace on: Python's allocations are counted (SPRIGCAST_TRACE_MEMORY)")
    return True


def python_memory_growth() -> str:
    """"python allocations 412 MB (+88 since the last line): +60 MB engine.py:2210, ..." while tracing, else ""."""
    import tracemalloc

    global _trace_before
    if not tracemalloc.is_tracing():
        return ""
    snap = tracemalloc.take_snapshot().filter_traces((tracemalloc.Filter(False, tracemalloc.__file__),))
    total = sum(stat.size for stat in snap.statistics("filename"))
    text = f"python allocations {total / 2**20:.0f} MB"
    if _trace_before is not None:
        before_snap, before_total = _trace_before
        diff = [d for d in snap.compare_to(before_snap, "lineno") if d.size_diff]
        diff.sort(key=lambda d: -abs(d.size_diff))
        text += f" ({(total - before_total) / 2**20:+.1f} MB since the last line)"
        top = [f"{d.size_diff / 2**20:+.1f} MB in {d.count_diff:+,} at {_traced_at(d.traceback)}"
               for d in diff[:TRACE_TOP] if abs(d.size_diff) >= 2**18]
        if top:
            text += ": " + "; ".join(top)
    _trace_before = (snap, total)
    return text


def _traced_at(traceback) -> str:
    frame = traceback[0]
    parts = frame.filename.replace("\\", "/").split("/")
    return f"{'/'.join(parts[-2:])}:{frame.lineno}"


# Programs SprigCast runs beside itself, name -> a call giving the process id (None when it isn't running): their
# memory isn't in SprigCast's own lines. The page helper held 1,486 MB on the PC (2026-11-21) with nothing in the
# log to say so, or whether a page that played video gave its memory back.
helper_processes: dict[str, Callable[[], int | None]] = {}


_helper_was: dict[str, float] = {}  # helper name -> its committed MB at its last line


def helper_change(name: str, committed_mb: float, reason: str = "") -> str:
    """What goes after a helper's memory line: its own change since its last line, and why the line was written
    when that isn't SprigCast's own growth. The line used to repeat SprigCast's "(grew 834 MB in 60 s)", which read
    as the helper's growth (PC test 2026-11-21: the helper had grown 328 MB of it)."""
    was = _helper_was.get(name)
    _helper_was[name] = committed_mb
    parts = [] if was is None or round(committed_mb - was) == 0 else \
        [f"{committed_mb - was:+,.0f} MB since its last line"]
    if reason and not reason.startswith("grew "):
        parts.append(reason)
    return f" ({', '.join(parts)})" if parts else ""


def helper_memory_line(name: str, pid: int, process=None, total: list | None = None) -> str | None:
    """"page helper memory: committed 1,486 MB in 9 processes (biggest 610, 240, 180 MB), Task Manager 1,091 MB":
    the helper and every process it started (a browser helper's page, graphics and network processes)."""
    try:
        import psutil

        if process is None and sys.platform == "win32":
            # psutil's children() reads every process on the PC holding Python's lock: 155-168 ms each 10-minute
            # line, and the engine woke 147-162 ms late each time (PC, build 43, 2026-12-05). The list comes from
            # Windows' own snapshot instead, through calls that let go of the lock.
            procs = [psutil.Process(p) for p in [pid, *windows_descendants(pid)]]
        else:
            top = (process or psutil.Process)(pid)
            procs = [top, *top.children(recursive=True)]
        committed, shown, kinds = [], 0.0, []
        for proc in procs:
            try:
                info = proc.memory_info()
            except Exception:  # noqa: BLE001 - ended meanwhile, or not ours to read
                continue
            committed.append(float(getattr(info, "private", None) or info.rss) / 1e6)
            kinds.append(process_kind(proc, proc is procs[0]))
            shown += float(info.rss) / 1e6
    except Exception:  # noqa: BLE001
        return None
    if not committed:
        return None
    pairs = sorted(zip(committed, kinds), key=lambda pair: -pair[0])
    committed = [mb for mb, _ in pairs]
    if total is not None:
        total.append(sum(committed))
    # which process each of the biggest is (Dew, 0.7 build 3: 474 -> 938 MB and 7 -> 10 processes, and the line
    # couldn't say whether pages, graphics or the network grew)
    biggest = ", ".join(f"{mb:,.0f}{f' {kind}' if kind else ''}" for mb, kind in pairs[:4])
    return (f"{name} memory: committed {sum(committed):,.0f} MB in {len(committed)} process"
            f"{'es' if len(committed) != 1 else ''} (biggest {biggest} MB), in use {shown:,.0f} MB")


CHROMIUM_KINDS = {"renderer": "page", "gpu-process": "graphics", "utility": "utility", "zygote": "zygote",
                  "crashpad-handler": "crash"}
UTILITY_KINDS = {"network": "network", "storage": "storage", "audio": "audio", "video_capture": "capture",
                 "data_decoder": "decoder"}


def process_kind(proc, top: bool = False) -> str:
    """What a helper's process is, from its start line: "main" for the helper itself, else Chromium's --type
    ("page" for a renderer, "graphics", "network", "audio"...); "" when it can't be read."""
    if top:
        return "main"
    try:
        line = proc.cmdline()
    except Exception:  # noqa: BLE001 - ended meanwhile, or not ours to read
        return ""
    kind = sub = ""
    for arg in line:
        if arg.startswith("--type="):
            kind = arg[7:]
        elif arg.startswith("--utility-sub-type="):
            sub = arg[19:].lower()
    if kind == "utility":
        for key, word in UTILITY_KINDS.items():
            if key in sub:
                return word
    return CHROMIUM_KINDS.get(kind, kind)


def windows_descendants(pid: int) -> list[int]:
    """Every process started by `pid`, and by those, from one Toolhelp snapshot (ctypes lets go of Python's lock
    for each call; psutil's own walk holds it the whole time)."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):  # PROCESSENTRY32W
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return []
    parents: dict[int, list[int]] = {}
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        more = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            parents.setdefault(int(entry.th32ParentProcessID), []).append(int(entry.th32ProcessID))
            more = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return descendants(pid, parents)


def descendants(pid: int, parents: dict[int, list[int]]) -> list[int]:
    """The processes under `pid` in a parent -> children map (a pid reused by an unrelated process never loops)."""
    out, seen, todo = [], {pid}, [pid]
    while todo:
        for child in parents.get(todo.pop(), []):
            if child not in seen:
                seen.add(child)
                out.append(child)
                todo.append(child)
    return out


def log_helper_memory(reason: str = "") -> None:
    """Each helper program's memory line, from a thread of its own (listing a process's children walks every
    process on the PC)."""
    import threading

    running = [(name, pid) for name, find in sorted(helper_processes.items()) if (pid := _helper_pid(find))]
    if not running:
        return

    def look() -> None:
        for name, pid in running:
            total: list = []
            line = helper_memory_line(name, pid, total=total)
            if line:
                log.info("%s%s", line, helper_change(name, total[0], reason) if total else "")

    threading.Thread(target=look, name="sprigcast-helper-memory", daemon=True).start()


def _helper_pid(find) -> int | None:
    try:
        return find()
    except Exception:  # noqa: BLE001
        return None


SETTLE_SAY_AT = 1000


def settle() -> float:
    """At rest (nothing recorded or streamed): look through everything once, frozen included, so cycles
    from the show (a stopped encoder, a closed window) are freed; then freeze again. Returns ms."""
    began = time.perf_counter()
    gc.unfreeze()
    freed = gc.collect()
    gc.freeze()
    ms = 1000 * (time.perf_counter() - began)
    if freed >= SETTLE_SAY_AT:  # how much of what was kept aside was only cycles, and how much is really in use
        log.info("python cleanup: %d objects were left in cycles and are freed, %d kept", freed, gc.get_freeze_count())
    return ms


HIGHEST, ABOVE_NORMAL = 2, 1  # Windows' THREAD_PRIORITY_* values


# Stall watch: Python's lock held so long that nothing else ran. The 2026-11-16 soak had hitches of
# 280 and 750 ms that landed in whichever step the render thread was in (a camera, the canvases), with
# no garbage collection at the time. A small thread wakes every 50 ms; when it wakes far too late,
# it notes where every busy thread is right then, which names the one that held the lock.
STALL_MS = 200.0
STALL_EVERY_S = 10.0
# "Everything waited" means a thread held Python's lock, but the watch can only look once it has the lock back,
# when that thread has moved on. It used to have Python's fault handler print every thread's stack from a thread
# of its own while the lock was held (SPRIGCAST_STALL_DUMPS=1): that reads the stacks of threads that are still
# running, and it killed SprigCast three times on the PC (2026-11-17 20:57, 2026-11-18 12:21 and twice on
# 2026-11-19 09:52, each an access violation in python312.dll reading a frame that was going away). It is gone:
# nothing reads a running thread's stack without holding Python's lock any more, except the exit guard below when
# SprigCast is ending anyway. (thread_stacks holds the lock while the lines are written: no thread runs Python then.)
STALL_DUMPS_ENV = ("SPRIGCAST_STALL_DUMPS", "SPRIGCAST_STALL_DUMP_MS")  # no longer read: said once at start
_IDLE_CALLS = {"_write_lines",  # (the stream report's writer waiting for a line: it was in every stall line)
               "wait", "sleep", "get", "select",
               "_select",  # (a local page only listening, on Windows: Video Requests' was named in 16 waits, 12-31)
               "_wait_for_tstate_lock", "join", "acquire", "run_forever",
               "_run_once", "_poll", "accept", "recv", "read", "readinto", "wait_for", "exec", "_worker",
               "_next_chunk",  # (Linux sound's reader waiting on parec / pw-record, sources/pulse.py)
               "_x11_packets"}  # (X11 screen capture waiting for its next picture, sources/capture.py)


def busy_stacks(skip: set[int] | None = None) -> str:
    """"name at file.py:line func <- file.py:line func" for each thread not waiting, newest call first."""
    import threading

    names = {t.ident: t.name for t in threading.enumerate()}
    parts = []
    for ident, stack in thread_stacks().items():
        if skip and ident in skip:
            continue
        if not stack or stack[0][2] in _IDLE_CALLS:
            continue
        parts.append(f"{names.get(ident, ident)} at {_told(stack, 3)}")
    return "; ".join(parts) or "no Python thread busy (native code or the system)"


_watch_args: dict = {}  # how the stall watch was started, to start it again (keep_watching)
WATCH_CHECK_BEATS = 50  # the window's beat looks every 5 s that the stall watch still runs


def keep_watching() -> bool:
    """Start the stall watch again if it stopped (it never should). True if it had to."""
    import threading

    if not _watch_args or any(t.name == "sprigcast-stall-watch" and t.is_alive() for t in threading.enumerate()):
        return False
    log.warning("stall watch had stopped: started again")
    watch_stalls(**_watch_args)
    return True


def old_stall_switches(environ=None) -> list[str]:
    """The stall-dump switches that are set: they do nothing now, and the log says so."""
    import os

    found = [name for name in STALL_DUMPS_ENV if (environ if environ is not None else os.environ).get(name)]
    if found:
        log.warning("%s is set but no longer used: printing every thread's stack during a stall could crash "
                    "SprigCast", " / ".join(found))
    return found


_last_stall = {"at": float("-inf"), "ms": 0.0}  # the stall watch's last long wait (monotonic end, how long)


_stood_still = [0.0]  # seconds the whole of SprigCast stood still (waits of LONG_WAIT_MS or more), this run


def note_stall(late_ms: float, at: float | None = None) -> None:
    """The whole of SprigCast waited this long just now (the stall watch; tests)."""
    _last_stall.update(at=time.monotonic() if at is None else at, ms=late_ms)
    _stood_still[0] += late_ms / 1000.0


def stood_still_s() -> float:
    """How long SprigCast has stood still this run, all told: the computer hung or slept, nothing could draw."""
    return _stood_still[0]


def stalled_within(seconds: float, min_ms: float = 1000.0, now: float | None = None) -> bool:
    """Whether everything waited at least min_ms in the last `seconds`: the PC stood still (paging on a PC with
    little memory, a driver), so whatever fell behind meanwhile isn't the network's doing."""
    now = time.monotonic() if now is None else now
    return _last_stall["ms"] >= min_ms and now - _last_stall["at"] <= seconds


# Everything standing still for good (Python's lock held and never let go) stops the stall watch and the log too: the
# 24/7 Mac went silent at 11:34 on 2026-12-30 and nothing said why. A thread of the engine's own, which needs no lock,
# then has every thread's place written to crash.log. Mac and Linux. SPRIGCAST_NO_FREEZE_NOTE=1 turns it off.
FREEZE_S = 60
_freeze_beat = [None]


def note_freezes(file, lib=None, seconds: int = FREEZE_S) -> bool:
    """Start that watch, writing to `file` (crash.log, open for the whole run). True once it watches."""
    if sys.platform == "win32" or file is None or os.environ.get("SPRIGCAST_NO_FREEZE_NOTE"):
        return False
    import faulthandler
    import signal

    try:
        if lib is None:
            from sprigcast import sprigcore

            lib = sprigcore._media_lib()
        if lib is None or not hasattr(lib, "sc_freeze_watch"):
            return False
        lib.sc_freeze_beat.restype, lib.sc_freeze_beat.argtypes = None, []
        faulthandler.register(signal.SIGUSR2, file=file, all_threads=True, chain=False)
        if lib.sc_freeze_watch(file.fileno(), int(seconds), int(signal.SIGUSR2)) != 0:
            return False
    except (OSError, RuntimeError, ValueError, AttributeError) as exc:
        log.info("a freeze won't be noted in crash.log: %s", exc)
        return False
    _freeze_beat[0] = lib.sc_freeze_beat
    return True


# "Everything waited" with no name: the stacks are read after the wait, when the thread that held Python's lock has
# moved on (three switches to Main on the PC, 471 to 748 ms, build 17, 2026-12-31). The engine's own thread, which needs
# no lock, notes each Python thread's CPU while it lasts (native/core/src/stall_look.cpp), so the line can say whether
# only Python waited or the whole of SprigCast did, and who worked. SPRIGCAST_NO_STALL_LOOK=1 turns it off.
LOOK_ROOM = 128  # threads asked about at most


class _StallLook:
    def __init__(self, lib):
        import ctypes

        self.lib, self.told = lib, ()
        ids, ms = ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(ctypes.c_double)
        lib.sc_stall_watch.restype, lib.sc_stall_watch.argtypes = ctypes.c_int, [ids, ctypes.c_int]
        lib.sc_stall_beat.restype, lib.sc_stall_beat.argtypes = None, []
        lib.sc_stall_read.restype, lib.sc_stall_read.argtypes = ctypes.c_int, [ms, ids, ms, ms, ctypes.c_int]

    def beat(self) -> None:
        import ctypes

        ids = tuple(t.native_id for t in threading.enumerate() if t.native_id)[:LOOK_ROOM]
        if ids != self.told:
            self.told = ids
            self.lib.sc_stall_watch((ctypes.c_uint64 * len(ids))(*ids), len(ids))
        self.lib.sc_stall_beat()

    def words(self, late_ms: float) -> str:
        import ctypes

        facts, ids = (ctypes.c_double * 4)(), (ctypes.c_uint64 * LOOK_ROOM)()
        cpu, system = (ctypes.c_double * LOOK_ROOM)(), (ctypes.c_double * LOOK_ROOM)()
        n = self.lib.sc_stall_read(facts, ids, cpu, system, LOOK_ROOM)
        if n < 0:
            return ""
        threads = {t.native_id: t for t in threading.enumerate()}
        used = [(cpu[i], system[i], threads.get(ids[i])) for i in range(n)]
        return look_words(late_ms, list(facts), [(ms, in_system, t.name if t else "a thread that has ended",
                                                  t.ident if t else None) for ms, in_system, t in used])


def look_words(late_ms: float, facts, used) -> str:
    """"; only Python waited: in its last 430 ms MainThread used 410 ms of CPU (300 in the system itself), now at ...".
    facts and used: as sc_stall_read fills them, used with each thread's name and ident."""
    kept, looked, whole, _whole_system = facts
    if kept >= late_ms / 2:
        return f"; the whole of SprigCast was kept from running for {kept:.0f} ms of it, not only Python"
    if looked <= 0:
        return "; only Python waited"
    busy = sorted((u for u in used if u[0] >= looked / 5), key=lambda u: -u[0])[:2]
    if not busy:
        if whole >= looked / 2:  # one just started, or the engine's own: the numbers can't say that it was Python's
            return (f"; only Python waited, and in its last {looked:.0f} ms none of Python's known threads worked, "
                    f"though all of SprigCast used {whole:.0f} ms of CPU")
        rest = f" (all of SprigCast: {whole:.0f} ms)" if whole >= 0 else ""
        return (f"; only Python waited, and in its last {looked:.0f} ms no Python thread worked{rest}: one held "
                "Python's lock while it waited for something else")
    stacks = thread_stacks()
    parts = []
    for ms, in_system, name, ident in busy:
        inside = f" ({in_system:.0f} in the system itself)" if in_system >= 0 else ""
        place = _told(stacks.get(ident) or [], 3)
        parts.append(f"{name} used {ms:.0f} ms of CPU{inside}" + (f", now at {place}" if place else ""))
    return f"; only Python waited: in its last {looked:.0f} ms " + "; ".join(parts)


def stall_look():
    """The engine's look at who holds everything up, or None (an older engine, switched off)."""
    if os.environ.get("SPRIGCAST_NO_STALL_LOOK"):
        return None
    try:
        from sprigcast import sprigcore

        lib = sprigcore._media_lib()
        return _StallLook(lib) if lib is not None and hasattr(lib, "sc_stall_read") else None
    except Exception as exc:  # noqa: BLE001 (a diagnostic: never in the way)
        log.info("the log won't say who held everything up: %s", exc)
        return None


SHARED_MS = 250.0  # the watch's own work taking this long is said: many threads took turns, no one held Python


def watch_stalls(clock=time.perf_counter, interval: float = 0.05) -> None:
    """Start the stall watch (once). Logs at most one line every STALL_EVERY_S."""
    import threading

    if any(t.name == "sprigcast-stall-watch" for t in threading.enumerate()):
        return
    _watch_args.update(clock=clock, interval=interval)
    old_stall_switches()

    def run():
        me = {threading.get_ident()}
        thread_stacks()  # its file made now, not in the middle of the first stall
        logged = float("-inf")
        shared_at = failed_at = float("-inf")
        look = stall_look()
        while True:
            # From here, not from the last look: what this thread does itself (every thread's stack for "the window
            # didn't answer", the log) takes long while many threads share Python, and was told as a wait of
            # everything's. The three switches to Main on the PC (build 17, 2026-12-31: 571, 748 and 472 ms) each came
            # right after such a line, and the window wrote two lines of its own during the last one.
            last = clock()
            time.sleep(interval)
            try:  # nothing here may ever stop the watch
                if _freeze_beat[0] is not None:
                    _freeze_beat[0]()
                now = clock()
                late = 1000 * (now - last - interval)
                worked = time.thread_time()
                if late >= LONG_WAIT_MS:
                    note_stall(late)
                if late >= STALL_MS and now - logged >= STALL_EVERY_S:
                    logged = now
                    who = look.words(late) if look is not None else ""
                    log.info("everything waited %.0f ms%s; busy then: %s%s%s%s", late, who, busy_stacks(me),
                             memory_pressure(), work_meanwhile(now) if late >= LONG_WAIT_MS else "", screens_note())
                note_work(now)
                _check_window(now)
                _check_busy(now)
                took = 1000 * (clock() - now)
                if took >= SHARED_MS and now - max(shared_at, logged) >= STALL_EVERY_S:
                    shared_at = now
                    _only, who, rest = (look.words(took) if look is not None else "").partition("; only Python waited: in")
                    who = f"; in{rest}" if who else ""
                    log.info("Python was shared by many: this watch's own %.0f ms of work took %.0f ms%s",
                             1000 * (time.thread_time() - worked), took, who)
                if look is not None:
                    look.beat()
            except Exception:  # noqa: BLE001
                if time.monotonic() - failed_at >= STALL_EVERY_S:  # said once in a while, never a flood
                    failed_at = time.monotonic()
                    log.exception("stall watch: a check failed; still watching")
    threading.Thread(target=run, name="sprigcast-stall-watch", daemon=True).start()


# SprigCast closing: if it hasn't ended EXIT_LIMIT_S after the window closed, it ends anyway. faulthandler's
# timer does it from a thread of its own, without Python's lock, so a thread stuck holding the lock (or in the
# graphics driver) can't stop it; every thread's stack goes to the log first. The native simple run
# (2026-11-18) had SprigCast still running 15 s after its window was told to close, and it had to be killed.
EXIT_LIMIT_S = 20.0
_dump_lock = threading.Lock()
_closing: dict = {"at": None, "file": None, "on": False}  # on: set by app/main.py (never in tests)


def exit_guard(limit_s: float = EXIT_LIMIT_S) -> None:
    """The window is closing (everything worth keeping is saved): end the process if it's still here after
    limit_s. Once."""
    import faulthandler
    import logging as _logging

    with _dump_lock:
        if _closing["at"] is not None or not _closing["on"]:
            return
        _closing["at"] = time.monotonic()
        stream = next((h.stream for h in _logging.getLogger().handlers
                       if isinstance(h, _logging.FileHandler) and getattr(h, "stream", None) is not None), None)
        try:
            if stream is not None:
                stream.write(f"(if SprigCast is still closing in {limit_s:.0f} s, it ends then; "
                             "the stacks below show what held it)\n")
                stream.flush()
            faulthandler.dump_traceback_later(limit_s, repeat=False, file=stream or sys.stderr, exit=True)
            _closing["file"] = stream
        except (RuntimeError, ValueError, OSError, AttributeError):
            log.warning("exit guard not set", exc_info=True)


def use_exit_guard(on: bool = True) -> None:
    """SprigCast itself (app/main.py) closes with the guard; tests that close windows don't."""
    _closing["on"] = on



# A step that should be quick (a render tick) can be held up without Python's lock held, inside the graphics
# driver: then nothing else stops and "everything waited" never shows. The step says when it starts and ends;
# if it runs past BUSY_STALL_S the stall watch notes where its thread is, and the step's own log line says so.
BUSY_STALL_S = 0.15
_busy: dict[str, list] = {}  # name -> [thread ident, started (perf_counter), where or None]


def busy_begin(name: str) -> None:
    import threading

    _busy[name] = [threading.get_ident(), time.perf_counter(), None]


def busy_end(name: str) -> str | None:
    """Where the step's thread was when it ran long, or None."""
    entry = _busy.pop(name, None)
    return entry[2] if entry is not None else None


def _check_busy(now: float) -> None:
    for entry in list(_busy.values()):
        if entry[2] is not None or now - entry[1] < BUSY_STALL_S:
            continue
        stack = thread_stacks().get(entry[0])
        if stack is None:
            continue
        entry[2] = _told(stack, 4) or "?"


# The window's own thread: a timer on it beats every UI_BEAT_MS; when the beat stops for UI_STALL_MS the stall
# watch notes where that thread is, and logs it with how long the window didn't answer once it answers again.
# (The PC saw the window busy 1.6 s some 10 s after a minimized start, with nothing in the log.)
UI_BEAT_MS = 100
UI_STALL_MS = 250.0
# Fine mode, for the PC's pop-up sweep (SPRIGCAST_UI_STALL_MS=50): every stall from that many ms is logged, with
# where the window's thread was. The beat and the watch then run faster (UI_FINE_BEAT_MS, UI_FINE_WATCH_S) and the
# stack is taken half way, so a short stall is caught while it's still going; one that ends short of the limit is
# dropped. Off unless asked for: it costs a little Python many times a second.
UI_FINE_BEAT_MS = 10
UI_FINE_WATCH_S = 0.01
UI_FINE_MIN_MS = 20.0
_ui = {"beat": None, "ident": None, "where": None, "since": 0.0, "clock": time.perf_counter, "fine": None}


def ui_fine_ms(environ=None) -> float | None:
    """The fine-mode limit asked for in SPRIGCAST_UI_STALL_MS, or None (the usual UI_STALL_MS watch)."""
    import os

    text = (environ if environ is not None else os.environ).get("SPRIGCAST_UI_STALL_MS", "").strip()
    try:
        ms = float(text)
    except ValueError:
        return None
    return max(UI_FINE_MIN_MS, ms) if ms > 0 else None


def watch_window(environ=None) -> tuple[int, float]:
    """Set up the window watch: (the beat's ms, the stall watch's interval in s), fine if asked for."""
    fine = ui_fine_ms(environ)
    _ui["fine"] = fine
    if fine is None:
        return UI_BEAT_MS, 0.05
    log.info("window stalls logged from %.0f ms", fine)
    return UI_FINE_BEAT_MS, UI_FINE_WATCH_S


def screens_note() -> str:
    """"; the screens were turning on or off (Windows)" for a hold near that, so it reads as the frames' lines do
    (build 21, owner's PC: 444 and 878 ms holds as the screens went off and on, said as plain holds)."""
    from sprigcast.core import screens

    return f"; {screens.waking_words()}" if screens.changed_within(screens.NEAR_S) else ""


def ui_beat() -> None:
    """Call on the window's thread every UI_BEAT_MS (a QTimer in main.py)."""
    import threading

    young_collect()

    now = _ui["clock"]()
    fine, beat = _ui.get("fine"), _ui["beat"]
    if fine is not None and beat is not None:
        took = 1000 * (now - beat)
        if took >= fine:
            log.info("the window didn't answer for %.0f ms; it was at %s%s", took,
                     _ui["where"] or "(too short to catch where)", screens_note())
        _ui["where"] = None
    elif _ui["where"] is not None:
        took = 1000 * (now - _ui["since"])
        log.info("the window didn't answer for %.0f ms; it was at %s%s%s", took, _ui["where"],
                 work_meanwhile(since=_ui["since"]) if took >= LONG_WAIT_MS else "", screens_note())
        _ui["where"] = None
        freeze_ends(took)
    _ui["beat"], _ui["ident"] = now, threading.get_ident()
    _ui["beats"] = _ui.get("beats", 0) + 1
    if _ui["beats"] % (WATCH_CHECK_BEATS * (UI_BEAT_MS // UI_FINE_BEAT_MS if fine else 1)) == 0:
        keep_watching()


def ui_rest() -> None:
    """The window is closing: stop watching it (the beat stops with it)."""
    _ui["beat"], _ui["where"] = None, None


# A stall that goes on and on is looked at again, and said in the log while it lasts (at 10 s, 20 s, 40 s...):
# the one look at 250 ms can't tell a slow line from the place the window is really stuck, and a window that
# never answers again never wrote its line at all (a virtual PC without a graphics driver, 5 minutes, 2026-11-28).
UI_LONG_STALL_S = 10.0


def _long_stall(now: float, beat: float, ident) -> None:
    import threading

    due = _ui.get("long") or UI_LONG_STALL_S
    if now - beat < due:
        return
    _ui["long"] = 2 * due
    stack = thread_stacks().get(ident)
    if stack is None or _ui["beat"] != beat:
        return
    log.warning("the window has not answered for %.0f s; it is at %s; meanwhile %s", now - beat, _where(stack),
                busy_stacks({ident, threading.get_ident()}))


@contextlib.contextmanager
def waiting_on_user():
    """A question the streamer answers in their own time (the update offer at start): the window isn't stuck
    meanwhile, whatever the beat says. Mikedog151's log said "the window has not answered for 91-164 s" while the
    update question waited for his click (report SC-6WN4A4): the beat didn't come while that pop-up was up."""
    _ui["asking"] = _ui.get("asking", 0) + 1
    try:
        yield
    finally:
        _ui["asking"] -= 1
        if _ui["beat"] is not None:
            _ui["beat"], _ui["where"] = _ui["clock"](), None  # counting starts again from the answer
            _freeze.clear()  # (a freeze counted while it waited was the wait)


def _check_window(now: float) -> None:
    import threading

    if _ui.get("asking"):
        return
    beat, ident, fine = _ui["beat"], _ui["ident"], _ui.get("fine")
    limit = UI_STALL_MS if fine is None else fine / 2
    if beat is not None and _ui["where"] is not None:
        freeze_look(now, ident)
        _long_stall(now, beat, ident)
        return
    if beat is None or 1000 * (now - beat) < limit:
        return
    _ui["long"] = UI_LONG_STALL_S
    stack = thread_stacks().get(ident)
    if stack is None:
        return
    where = _where(stack)
    # Who else is running right then: a window held up on a trivial line is waiting for Python's lock, and
    # the thread holding it is among these (PC test 2026-11-17: 328 ms on a one-line check).
    others = busy_stacks({ident, threading.get_ident()})
    if _ui["beat"] != beat:
        return  # it answered meanwhile (fine mode looks often): this stack is from after the stall
    # Set once, whole: the window's thread may answer (ui_beat clears "where") at any moment. Adding to it in
    # a second step met None there once and stopped the watch for the rest of the session (2026-11-17).
    _ui["since"], _ui["where"] = beat, f"{where}; meanwhile {others}"
    if fine is None:
        freeze_begins(beat, where)


# A freeze report, for every time the window doesn't answer for FREEZE_REPORT_MS or more: one line saying which of
# SprigCast's threads used the CPU while it lasted (Python's by name, the engine's and encoders' by their own), how
# much of the whole PC that was, and where the window's thread was each FREEZE_LOOK_S. Mikedog151's 14 s freeze
# opening Stream details while live (build 39, 2026-12-03) said only "SprigCast used 63.4 s of CPU in 19 s" and
# the disks were idle: not paging, but which threads took it couldn't be told.
FREEZE_REPORT_MS = 2000.0
FREEZE_LOOK_S = 1.0
_freeze: dict = {}


def freeze_begins(beat: float, where: str) -> None:
    """The window's thread stopped answering at `beat` (the stall watch's thread): start counting."""
    try:
        from sprigcast.tools.cpuwhere import CpuWatch

        cpu = CpuWatch()
    except Exception:  # noqa: BLE001 (a diagnostic: never in the way)
        cpu = None
    first = where.split(" <- ")[0]
    _freeze.clear()
    _freeze.update(beat=beat, cpu=cpu, looks={first: 1}, tries=1, last=_ui["clock"](), memory=memory_pressure())


def freeze_look(now: float, ident) -> None:
    """While the window doesn't answer: where its thread is, once every FREEZE_LOOK_S."""
    if not _freeze or now - _freeze.get("last", now) < FREEZE_LOOK_S:
        return
    _freeze["last"] = now
    _freeze["tries"] = _freeze.get("tries", 0) + 1
    stack = thread_stacks().get(ident)
    if stack is None:
        return
    spot = _where(stack, 3).split(" <- ")[0]
    looks = _freeze.setdefault("looks", {})
    looks[spot] = looks.get(spot, 0) + 1


def freeze_report(took_ms: float, record: dict) -> str:
    """The freeze report line for a record (freeze_begins/freeze_look)."""
    looks = record.get("looks") or {}
    seen = sum(looks.values())
    spots = ", ".join(f"{spot} ({n} of {seen})" for spot, n in sorted(looks.items(), key=lambda kv: -kv[1])[:4])
    wanted = max(1, int(took_ms / 1000 / FREEZE_LOOK_S))
    line = (f"freeze report: the window didn't answer for {took_ms / 1000:.1f} s; its thread was at {spots or '?'}"
            f" ({seen} looks of the {wanted} due: fewer means Python itself was held up)")
    cpu = record.get("cpu")
    if cpu is not None:
        try:
            whole, threads = cpu.busiest()
            top = ", ".join(f"{name} {share:.0f}" for name, share in threads[:10] if share >= 1)
            line += f"; SprigCast used {whole:.0f}% of the whole {MACHINE}'s CPU meanwhile; by thread, % of one core: "
            line += top or "idle"
        except Exception:  # noqa: BLE001
            pass
    return line + (record.get("memory") or "")


def freeze_ends(took_ms: float) -> None:
    """The window answers again: a freeze of FREEZE_REPORT_MS or more gets its report, written off this thread
    (reading every thread's CPU can take a moment on a slow PC)."""
    record = dict(_freeze)
    _freeze.clear()
    if took_ms < FREEZE_REPORT_MS or not record:
        return

    def write() -> None:
        try:
            log.info(freeze_report(took_ms, record))
        except Exception as exc:  # noqa: BLE001
            log.debug("freeze report: %s", exc)

    threading.Thread(target=write, name="sprigcast-freeze-report", daemon=True).start()


def _where(stack, depth: int = 12) -> str:
    """Where a thread is: its innermost frames, file:line name, innermost first. Inside an import, Python's
    own import machinery is left out and the modules being loaded are named (the PC saw 2.4 s and 5.7 s in
    "<frozen importlib…>" with no clue which module). A module still being found or read has no line of its own
    yet: then only the ones that asked for it are named."""
    import os

    if not any(name == "_find_and_load" and file.startswith("<frozen") for file, _line, name in stack):
        return _told(stack, depth) or "?"
    loading = [os.path.splitext(os.path.basename(file))[0] for i, (file, _line, name) in enumerate(stack)
               if name == "<module>" and i + 1 < len(stack) and stack[i + 1][0].startswith("<frozen")]
    text = _told([f for f in stack if not f[0].startswith("<frozen")], depth) or "?"
    # outermost first: what the code asked for, then what that pulled in
    return f"loading {' > '.join(loading[::-1]) or 'a module'}: {text}"


QUICK_SWITCH_S = 0.0001  # Python's lock handed over this often while a window is made (app/theme.py ui_burst)
SPIN_CORES = 8


def quick_switch_s(cores: int | None = None) -> float:
    """How often waiting threads may ask for Python's lock while a window is made. On Windows, Python cuts the wait
    down to whole milliseconds (condvar.h: us/1000), so under 1 ms each waiting thread asks again without any pause
    and fills a core. With few cores, the threads that run ahead of the window's (raise_thread_priority: the render
    thread, the encoder's, the stream's) then kept the thread holding the lock from running at all: a 4-core PC
    stopped for up to 10 s as pop-ups opened live, and Twitch dropped (Mikedog151, report SC-UAMXJJ, 2026-12-29).
    SPRIGCAST_QUICK_SWITCH=1: 0.1 ms everywhere, as before."""
    cores = cores or os.cpu_count() or 1
    if sys.platform == "win32" and cores < SPIN_CORES and not os.environ.get("SPRIGCAST_QUICK_SWITCH"):
        return 0.001
    return QUICK_SWITCH_S


def raise_thread_priority(level: int = HIGHEST) -> bool:
    """Run the calling thread at Windows' "highest" (or `level`) thread priority. True if it took effect."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentThread.restype = ctypes.c_void_p
        kernel32.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
        return bool(kernel32.SetThreadPriority(kernel32.GetCurrentThread(), level))
    except Exception as exc:
        log.info("could not raise thread priority: %s", exc)
        return False


def log_with_memory(logger, message: str, *args) -> None:
    """logger.info(message, *args, memory_line()) on a thread of its own: Windows works out the private working set
    by walking the process's pages, and on a 4 GB PC that was paging it held the window 1.8 s right after the
    stream stopped (Mikedog151 2026-11-25)."""
    import threading

    def work() -> None:
        try:
            logger.info(message, *args, memory_line())
        except Exception:  # noqa: BLE001 (only a log line)
            pass

    threading.Thread(target=work, name="memory line", daemon=True).start()


def memory_line() -> str:
    """Where memory is, for the log when a recording or the stream stops: what Task Manager shows, what is
    committed, how many Python objects (and which kinds most), and how many threads. Next to each other
    over a long show they tell a leak (one count climbing) from the graphics driver or the heap holding on."""
    import collections
    import threading

    parts = []
    try:
        import psutil

        info = psutil.Process().memory_info()
        shown = None
        if sys.platform == "win32":
            from sprigcast.app.resources import windows_private_working_set

            shown = windows_private_working_set()
        shown_by = {"darwin": "Activity Monitor", "win32": "Task Manager"}.get(sys.platform, "resident")
        parts.append(f"{shown_by} {(shown or info.rss) / 1e6:.0f} MB")
        committed = getattr(info, "private", None)
        if committed:
            parts.append(f"committed {committed / 1e6:.0f} MB")
    except Exception:
        pass
    objects = kinds_now()
    kinds = collections.Counter(objects).most_common(5)
    # Only what was made since the last tidy (every 10 s): the rest is kept aside and counted there. "python
    # objects 199" beside the usual thousands read as something lost (PC test 2026-11-21).
    parts.append(f"python objects since the last tidy {len(objects):,} (" + ", ".join(f"{k.__name__} {n:,}" for k, n in kinds) + ")")
    del objects
    parts.append(f"python threads {threading.active_count()} ({thread_names()})")
    return "; ".join(parts)


def thread_names(threads=None) -> str:
    """"sprigcast-audio, sprigcast-worker ×4, Thread ×2": which threads run, to find ones idle for no reason."""
    import collections
    import re
    import threading

    names = collections.Counter(re.sub(r"[-_]\d+", "", t.name).strip() or "thread"
                                for t in (threading.enumerate() if threads is None else threads))
    return ", ".join(f"{name} ×{n}" if n > 1 else name for name, n in sorted(names.items()))


_faults_seen: tuple[float, int] | None = None  # (time, this process's page faults) at the last memory_pressure


# A wait of seconds is either SprigCast working (Python's lock held by a long step) or SprigCast waiting for
# the PC (its pages or files coming off a hard drive, a driver). The stacks can't tell: they are read after the
# wait. What SprigCast and the disk did meanwhile can: little CPU and a busy disk is the PC, a second of CPU for
# each second waited is SprigCast (a 4 GB PC with a hard drive waited 7 to 12 s three times in an hour's stream:
# a tester, 2026-11-28). Noted every WORK_NOTE_S by the stall watch, so the count starts just before the wait.
LONG_WAIT_MS = 1000.0
WORK_NOTE_S = 5.0
_work: dict = {"at": float("-inf"), "cpu": 0.0, "disk": None}


def _disk_counts():
    """(bytes read, bytes written, seconds the disks spent on it) since the PC started, or None."""
    try:
        import psutil

        io = psutil.disk_io_counters()
        return (io.read_bytes, io.write_bytes, (io.read_time + io.write_time) / 1000.0) if io is not None else None
    except Exception:  # noqa: BLE001 (a diagnostic: never in the way)
        return None


def note_work(now: float, every: float = WORK_NOTE_S) -> None:
    """Remember what SprigCast and the disks have done so far (at most once every WORK_NOTE_S)."""
    if now - _work["at"] < every:
        return
    _work["earlier"] = (_work["at"], _work["cpu"], _work["disk"])  # for a wait that began before this note
    _work.update(at=now, cpu=time.process_time(), disk=_disk_counts())


def work_meanwhile(now: float | None = None, cpu=None, disk=None, since: float | None = None) -> str:
    """"; in the 12 s before, SprigCast used 0.4 s of CPU; the disks read 212 MB, wrote 3 MB and were busy 11.0 s":
    what happened since the last note (from just before the wait, to a few seconds). Empty when unknown."""
    try:
        now = time.perf_counter() if now is None else now
        cpu = time.process_time() if cpu is None else cpu
        disk = _disk_counts() if disk is None else disk
        at, cpu_then, before = _work["at"], _work["cpu"], _work["disk"]
        # The window's own wait goes on while the watch keeps noting: a 4 s wait was told with "in the 0 s
        # before" (2026-11-28). When the newest note fell inside the wait (`since`: when it began), the one
        # before it is the one to compare with.
        earlier = _work.get("earlier")
        if since is not None and at > since and earlier is not None and earlier[0] != float("-inf"):
            at, cpu_then, before = earlier
        if at == float("-inf"):
            return ""
        text = f"; in the {max(0.0, now - at):.0f} s before, SprigCast used {max(0.0, cpu - cpu_then):.1f} s of CPU"
        if disk is not None and before is not None:
            text += (f"; the disks read {max(0, disk[0] - before[0]) / 1e6:,.0f} MB, wrote "
                     f"{max(0, disk[1] - before[1]) / 1e6:,.0f} MB and were busy {max(0.0, disk[2] - before[2]):.1f} s")
        return text
    except Exception:  # noqa: BLE001
        return ""


def memory_pressure() -> str:
    """"; PC memory free 1,100 of 3,980 MB, page faults 2,310/s": whether a long wait was the PC paging (a 4 GB
    PC with a hard drive waited 12.8 s opening Settings, with nothing in the log to say why: Mikedog151,
    2026-11-23). Page faults are SprigCast's own since the last line (soft and hard together: Windows gives one
    count). Empty when unknown."""
    global _faults_seen
    try:
        import psutil

        ram = psutil.virtual_memory()
        text = f"; {MACHINE} memory free {ram.available / 1e6:,.0f} of {ram.total / 1e6:,.0f} MB"
        faults = getattr(psutil.Process().memory_info(), "num_page_faults", None)
        now = time.monotonic()
        if faults is not None:
            if _faults_seen is not None and now > _faults_seen[0]:
                text += f", page faults {(faults - _faults_seen[1]) / (now - _faults_seen[0]):,.0f}/s"
            else:  # the first line of the run: no earlier count to compare with (build check 2026-11-24)
                text += f", page faults {faults:,} since start"
            _faults_seen = (now, faults)
        return text
    except Exception:  # noqa: BLE001 (a diagnostic: never in the way)
        return ""


TRIM_KEEP_MB = 160  # what stays in memory at rest: the pages touched last (the window, the render loop)
# Below this much memory the working set is never trimmed. On a 4 GB PC with a hard drive the trimmed pages were
# soon reused by Windows, and every pop-up, bloom switch and stream start brought them back from the disk: the
# whole app froze 6-26 s at a time, 8 times in a 26-minute stream (Mikedog151, AMD E2-7110, 2026-11-24).
TRIM_MIN_RAM_GB = 6.0
_trim_skip_said = False


def _ram_gb() -> float | None:
    try:
        import psutil

        return psutil.virtual_memory().total / (1024 ** 3)
    except Exception:  # noqa: BLE001 (unknown: trim as before)
        return None


LOW_MEMORY_GB = TRIM_MIN_RAM_GB  # a PC under this does its background start-up work later and slower
_low_memory: bool | None = None


def low_memory(ram_gb: float | None = None) -> bool:
    """True on a PC with under LOW_MEMORY_GB of memory (worked out once; unknown counts as no). There, every module
    loaded and every log read in the background pushes the window's own pages out to the disk: on a 4 GB PC with
    a hard drive, start-up's warm-up froze the window 125 s and the report builder froze Settings 25 s (Mikedog151,
    2026-11-25)."""
    global _low_memory
    if ram_gb is not None:
        return ram_gb < LOW_MEMORY_GB
    if _low_memory is None:
        ram = _ram_gb()
        _low_memory = ram is not None and ram < LOW_MEMORY_GB
    return _low_memory


def trim_working_set(keep_mb: float = TRIM_KEEP_MB, kernel32=None, ram_gb: float | None = None) -> bool:
    """Windows: hand back to the system the pages the app hasn't touched in a while (what Task Manager counts),
    keeping the last-used keep_mb.

    After a long show the app keeps hundreds of MB of pages it touched once (encoder start-up, the clips
    buffer, frames in flight) that it won't touch again at rest. This used to empty the whole working set (14
    MB in Task Manager), so the next look at the window brought every page of the window, Qt and the graphics
    driver back one by one: SprigCast started minimized, or minimized at rest, took seconds to open fully.
    Windows trims the least recently used pages first, so the window and the render loop stay. True if
    Windows took it. Never on a PC with under TRIM_MIN_RAM_GB of memory (see there)."""
    global _trim_skip_said
    if sys.platform != "win32" and kernel32 is None:
        return False
    ram = _ram_gb() if ram_gb is None else ram_gb
    if ram is not None and ram < TRIM_MIN_RAM_GB:
        if not _trim_skip_said:
            _trim_skip_said = True
            log.info("memory: kept in place, not handed back (this %s has %.1f GB: pages handed back come back "
                     "from the disk later, freezing the window)", MACHINE, ram)
        return False
    try:
        import ctypes

        if kernel32 is None:
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            kernel32.SetProcessWorkingSetSizeEx.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t,
                                                             ctypes.c_uint32]
        keep = int(keep_mb * 1024 * 1024)
        # Soft limits (no QUOTA_LIMITS_HARDWS_* flags): the app grows past them again whenever it needs to.
        return bool(kernel32.SetProcessWorkingSetSizeEx(kernel32.GetCurrentProcess(), keep // 4, keep, 0))
    except Exception as exc:
        log.info("could not trim memory: %s", exc)
        return False


HOLD_MB = 200  # kept in memory while live or recording on a low-memory PC (hold_working_set)
HARDWS_MIN_ENABLE, HARDWS_MIN_DISABLE, HARDWS_MAX_DISABLE = 0x1, 0x2, 0x8
_held: bool = False
_hold_refused = False  # Windows said no once: not asked again every meter tick


def hold_working_set(on: bool, kernel32=None, hold_mb: float = HOLD_MB) -> bool:
    """Windows, on a low-memory PC (low_memory): while live or recording, keep at least hold_mb of the app in
    memory, so Windows can't page the window and the render loop out to the disk mid-show. On a 4 GB PC with a
    hard drive Windows cut SprigCast from 265 to 91 MB while live; every click then waited on the disk (Settings
    26 s, a menu 16 s, one frame 23 s) and the run ended in a crash (Mikedog151, build 38, 2026-12-03).
    on=False lets go again. Only the least used pages above the floor can be paged out. True if Windows took it."""
    global _held, _hold_refused
    if on == _held:
        return True
    if on and _hold_refused:
        return False
    if kernel32 is None and (sys.platform != "win32" or not low_memory()):
        return False
    try:
        import ctypes

        if kernel32 is None:
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentProcess.restype = ctypes.c_void_p
            kernel32.SetProcessWorkingSetSizeEx.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t,
                                                             ctypes.c_uint32]
        mb = 1024 * 1024
        if on:
            ok = kernel32.SetProcessWorkingSetSizeEx(kernel32.GetCurrentProcess(), int(hold_mb * mb), int(1536 * mb),
                                                     HARDWS_MIN_ENABLE | HARDWS_MAX_DISABLE)
        else:
            ok = kernel32.SetProcessWorkingSetSizeEx(kernel32.GetCurrentProcess(), 16 * mb, 512 * mb,
                                                     HARDWS_MIN_DISABLE | HARDWS_MAX_DISABLE)
        if ok:
            _held = on
            log.info("memory: %s", f"at least {hold_mb:.0f} MB kept in memory while live or recording (this {MACHINE} has "
                     "little memory: pages put out to the disk freeze the window when they come back)" if on else
                     "the floor kept while live or recording let go")
        else:
            _hold_refused = on
            log.info("memory: Windows refused to %s the floor (error %s)", "set" if on else "let go of",
                     getattr(ctypes, "GetLastError", lambda: "?")())
        return bool(ok)
    except Exception as exc:  # noqa: BLE001 (a help, never in the way)
        log.info("could not keep memory in place: %s", exc)
        return False


_trim_libc: list = []  # Linux: glibc's malloc_trim, once looked up ([None] where there is none)


def give_back_freed() -> float:
    """Linux: hand the system the memory SprigCast already freed but glibc kept (malloc_trim). MB given back, as
    far as the process's resident size tells; 0 elsewhere or when there's nothing to give.

    glibc keeps freed blocks for reuse and only hands back what sits at the very top of its heaps. A bloom full of
    plugins coming on air and going off again left Linux holding 100-200 MB more each time, never given back
    (Hemlock soak 2026-12-08: 376 -> 965 -> 1149 MB over two round trips); with the freed memory handed back it
    came down to the same 720 MB each time. Windows and macOS hand freed memory back by themselves."""
    if not sys.platform.startswith("linux"):
        return 0.0
    if not _trim_libc:
        try:
            import ctypes

            libc = ctypes.CDLL("libc.so.6")
            libc.malloc_trim.argtypes, libc.malloc_trim.restype = [ctypes.c_size_t], ctypes.c_int
            _trim_libc.append(libc.malloc_trim)
        except (OSError, AttributeError):  # musl and other C libraries without it
            _trim_libc.append(None)
    trim = _trim_libc[0]
    if trim is None:
        return 0.0
    try:
        import psutil

        process = psutil.Process()
        before = process.memory_info().rss
        trim(0)
        return max(0, before - process.memory_info().rss) / (1024 * 1024)
    except Exception:  # noqa: BLE001 (a nicety, never in the way)
        return 0.0


# glibc's own rule moves with use: once one 8 MB picture has been freed, every block up to that size comes from the
# heaps (up to 32 MB), where a small block kept above it holds its room for good. Build 4 on Linux went from 873 to
# 1,399 MB over a 48-minute soak, nearly all in the heaps (Lichen 2026-12-25). With the line fixed here, a big block
# goes straight back to Linux when it's freed: 47 plugins peaked at 694 MB instead of 1,049 and rested about 80 MB
# lower, with the same CPU and as many frames (Hemlock, cloud soak of 5 cycles, 2026-12-26).
BIG_BLOCK = 256 * 1024
_M_MMAP_THRESHOLD = -3  # (malloc.h)


def big_blocks_apart(env=None) -> bool:
    """Linux, at start: blocks from BIG_BLOCK up get pages of their own, never a place in glibc's heaps. True when
    set. SPRIGCAST_BIG_BLOCKS_TOGETHER=1 leaves glibc as it was, and so does its own MALLOC_MMAP_THRESHOLD_."""
    env = os.environ if env is None else env
    if (not sys.platform.startswith("linux") or env.get("SPRIGCAST_BIG_BLOCKS_TOGETHER") == "1"
            or env.get("MALLOC_MMAP_THRESHOLD_")):
        return False
    try:
        import ctypes

        libc = ctypes.CDLL("libc.so.6")
        libc.mallopt.argtypes, libc.mallopt.restype = [ctypes.c_int, ctypes.c_int], ctypes.c_int
        return bool(libc.mallopt(_M_MMAP_THRESHOLD, BIG_BLOCK))
    except (OSError, AttributeError):  # musl and other C libraries without it
        return False


def give_back_freed_later(why: str) -> None:
    """give_back_freed on a thread of its own (walking glibc's heaps takes a few ms), saying in the log what it
    gave back when that's 8 MB or more."""
    if not sys.platform.startswith("linux"):
        return

    def run() -> None:
        began = time.perf_counter()
        mb = give_back_freed()
        if mb >= 8:
            log.info("memory: %.0f MB freed %s handed back to Linux (%.0f ms)", mb, why,
                     (time.perf_counter() - began) * 1000)

    threading.Thread(target=run, name="give-back-memory", daemon=True).start()

def trim_working_set_later(done=None, compact: bool = False) -> None:
    """trim_working_set on a thread of its own: Windows walking the app's pages took 60-66 ms (PC 2026-11-18),
    the window waiting all that time when it ran there. done(trimmed) is called on that thread. compact (at rest
    after a show, nothing going out): first the heaps give back the large free stretches they keep
    (memory_map.compact_heaps), which commit counts though Task Manager doesn't."""

    def trim() -> None:
        if compact:
            given, began = 0, time.perf_counter()
            if sys.platform == "win32":
                try:
                    from sprigcast.core.memory_map import compact_heaps

                    given = compact_heaps()
                except Exception as exc:  # noqa: BLE001 (letting go is a nicety, never in the way)
                    log.debug("heap compact: %s", exc)
            if given >= 1024 * 1024:
                log.info("at rest: the heaps gave back %.0f MB they were keeping (%.0f ms)", given / (1024 * 1024),
                         (time.perf_counter() - began) * 1000)
            if sys.platform.startswith("linux"):
                mb = give_back_freed()
                if mb >= 8:
                    log.info("at rest: %.0f MB freed during the show handed back to Linux", mb)
            if sys.platform == "darwin":  # (only pop-ups closing did this: a Mac kept what a bloom switch had freed)
                mb = _mac_pressure_relief()
                if mb >= 8:
                    log.info("at rest: %.0f MB of freed memory handed back to macOS", mb)
        trimmed = trim_working_set()
        if done is not None:
            done(trimmed)

    threading.Thread(target=trim, name="trim-memory", daemon=True).start()


def private_mb() -> float:
    """The app's private memory in MB (Task Manager's "Memory" is close to it), for log lines; 0 if unknown."""
    try:
        import psutil

        info = psutil.Process().memory_info()
        return getattr(info, "private", info.rss) / 1e6  # private: Windows only (cheap, unlike a USS walk)
    except Exception:
        return 0.0


# Pop-ups giving memory back (U3, user 2026-12-09): opening Settings, Rewards or Optimize climbed from 192 to 438 MB
# on the PC (~796 MB on Linux) and stayed there after they closed. When a big pop-up closes and nothing is going out,
# the young objects it left are collected here (a few ms, on the window's thread: Qt objects are only freed there),
# then a worker hands the freed pages back to the system: Windows' heaps and working set, glibc's malloc_trim, the
# Mac's malloc zones. Several closing at once do it once. Never while live, recording or keeping clips: the pages
# would only fault back in mid-show.
POPUP_GIVE_BACK_S = 1.5
_popup_busy = [lambda: False]  # main_window sets what "going out" is
_popup_due = [0.0]
_popup_timer: list = []


def set_popup_busy(check) -> None:
    _popup_busy[0] = check


def _mac_pressure_relief() -> float:
    """macOS: the malloc zones give back free pages they keep (malloc_zone_pressure_relief). MB given back."""
    try:
        import ctypes

        libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        libc.malloc_zone_pressure_relief.restype = ctypes.c_size_t
        libc.malloc_zone_pressure_relief.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        return libc.malloc_zone_pressure_relief(None, 0) / (1024 * 1024)
    except Exception:  # noqa: BLE001 (a nicety)
        return 0.0


def popup_closed(name: str) -> None:
    """A big pop-up closed (window thread). Gives memory back POPUP_GIVE_BACK_S later, once for all that closed."""
    try:
        from PySide6.QtCore import QTimer
    except ImportError:
        return
    if not _popup_timer:
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(_give_back_after_popups)
        _popup_timer.append(timer)
    _popup_due[0] = time.monotonic()
    _popup_timer[0].setProperty("why", name)
    _popup_timer[0].start(int(POPUP_GIVE_BACK_S * 1000))


def _give_back_after_popups() -> None:
    try:
        if _popup_busy[0]():
            return
    except Exception:  # noqa: BLE001
        return
    why = str(_popup_timer[0].property("why") or "a pop-up") if _popup_timer else "a pop-up"
    before = _own_mb()
    tidy()

    def done(_trimmed: bool) -> None:
        after = _own_mb()
        if before and after and before - after >= 8:
            log.info("memory: %.0f MB given back after %s closed (%.0f -> %.0f MB)", before - after, why, before, after)

    trim_working_set_later(done, compact=True)


def _own_mb() -> float:
    """What the app holds, in MB. On Windows its private memory: the trim above also moves pages out of the working
    set (rss) that are still the app's and come back when used, so rss said "640 MB given back" for a window that
    takes about 20 (Dew, 0.7 build 6)."""
    try:
        import psutil

        info = psutil.Process().memory_info()
        return getattr(info, "private", info.rss) / (1024 * 1024)
    except Exception:  # noqa: BLE001
        return 0.0
