"""Everything running from one call to Windows (core/processes.py)."""

from __future__ import annotations

import ctypes
import os
import struct
import sys
import time

import pytest

from sprigcast.core import processes


def _entry(step: int, pid: int, parent: int, name_at: int, name: str, user_s: float, kernel_s: float) -> bytes:
    raw = bytearray(processes.ENTRY + 32)
    struct.pack_into("<I", raw, processes.NEXT, step)
    struct.pack_into("<qq", raw, processes.USER_TIME, int(user_s * 1e7), int(kernel_s * 1e7))
    struct.pack_into("<HH", raw, processes.NAME_LENGTH, len(name) * 2, len(name) * 2 + 2)
    struct.pack_into("<Q", raw, processes.NAME_BUFFER, name_at)
    struct.pack_into("<QQ", raw, processes.PID, pid, parent)
    return bytes(raw)


def test_the_answer_is_read_entry_by_entry():
    names = {1000: "Game.exe", 2000: "MsMpEng.exe"}
    size = processes.ENTRY + 32
    raw = (_entry(size, 0, 0, 0, "", 50.0, 0.0) + _entry(size, 4321, 4, 1000, names[1000], 1.5, 0.25)
           + _entry(0, 77, 4321, 2000, names[2000], 0.0, 3.0))
    got = processes.parse(raw, lambda at, count: names[at][:count])
    assert got == [processes.Running(0, 0, "", 50.0), processes.Running(4321, 4, "Game.exe", 1.75),
                   processes.Running(77, 4321, "MsMpEng.exe", 3.0)]
    assert processes.parse(b"", ctypes.wstring_at) == []


def _with_threads(step: int, pid: int, threads: list[tuple[int, float, float]], whose: int | None = None) -> bytes:
    raw = bytearray(processes.THREADS_AT + processes.A_THREAD * len(threads))
    struct.pack_into("<II", raw, 0, step, len(threads))
    struct.pack_into("<Q", raw, processes.PID, pid)
    for i, (tid, kernel_s, user_s) in enumerate(threads):
        at = processes.THREADS_AT + i * processes.A_THREAD
        struct.pack_into("<qq", raw, at, int(kernel_s * 1e7), int(user_s * 1e7))
        struct.pack_into("<QQ", raw, at + processes.THREAD_OF, pid if whose is None else whose, tid)
    return bytes(raw)


def test_a_processs_threads_come_from_the_same_answer():
    """Mike, build 17: counting threads asked Windows once for each of the PC's, and waited for Python each time."""
    first = _with_threads(processes.THREADS_AT + processes.A_THREAD, 4, [(8, 1.0, 0.0)])
    both = ctypes.create_string_buffer(first + _with_threads(0, 4321, [(11, 0.5, 1.0), (12, 0.0, 0.25)]))
    assert processes.parse_threads(memoryview(both)[:len(both) - 1], 4321) == {11: 1.5, 12: 0.25}
    with pytest.raises(OSError):
        processes.parse_threads(first, 4321)  # not in the list
    with pytest.raises(OSError):
        processes.parse_threads(_with_threads(0, 7, [(1, 0, 0)], whose=9), 7)  # another layout: nothing made up


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own list")
def test_windows_gives_this_processs_threads_in_one_call():
    import threading

    import psutil

    from sprigcast.core import pacing

    burnt = time.thread_time()
    while time.thread_time() - burnt < 0.2:
        pass
    done = threading.Event()
    waiting = [threading.Thread(target=done.wait, daemon=True) for _ in range(5)]
    for one in waiting:
        one.start()
    try:
        found = processes.own_threads()
        assert {threading.get_native_id(), *(t.native_id for t in waiting)} <= set(found)
        assert abs(found[threading.get_native_id()] - time.thread_time()) < 0.1  # the same clock as Python's own
        assert abs(len(found) - psutil.Process().num_threads()) <= 3
        assert abs(pacing._windows_thread_count() - len(found)) <= 3
    finally:
        done.set()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own list")
def test_windows_gives_this_process_and_its_parent_in_one_call():
    from sprigcast.sources import app_audio

    started = time.perf_counter()
    found = processes.snapshot()
    assert time.perf_counter() - started < 1.0
    me = next(p for p in found if p.pid == os.getpid())
    assert me.parent == os.getppid() and me.name.lower().startswith("python") and me.cpu_s > 0
    walked = {pid: (parent, name) for pid, parent, name in app_audio._toolhelp_processes()}
    same = [p for p in found if p.pid in walked and p.name]
    assert len(same) > 10 and sum(walked[p.pid] == (p.parent, p.name) for p in same) >= len(same) - 3
    assert app_audio._list_processes()  # the App sound scan takes it from there


@pytest.mark.skipif(sys.platform == "win32", reason="elsewhere psutil is asked")
def test_elsewhere_it_says_so():
    with pytest.raises(OSError):
        processes.snapshot()


def test_a_macs_list_comes_from_one_ps_run():
    """Maple's Mac (0.6 build 3): psutil's per-process walk under every App sound row froze the window 3-4 s."""
    text = ("    1     0   12:03.45 /sbin/launchd\n"
            "  812     1    0:01.50 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n"
            "  900   812 1-02:00:00 clang\n"
            "  bad line\n")
    found = processes.parse_ps(text)
    assert [(p.pid, p.parent, p.name) for p in found] == [(1, 0, "launchd"), (812, 1, "Google Chrome"),
                                                           (900, 812, "clang")]
    assert found[0].cpu_s == 723.45 and found[1].cpu_s == 1.5 and found[2].cpu_s == 86400 + 7200


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no fork")
def test_run_light_spawns_without_forking_sprigcast(monkeypatch):
    """Maple, build 18: ioreg every 3 s forked the big app and froze its frames each time."""
    import subprocess

    if not subprocess._USE_POSIX_SPAWN:
        pytest.skip("this system's subprocess can't posix_spawn")

    def no_fork(*_a, **_k):
        raise AssertionError("forked")

    monkeypatch.setattr(subprocess, "_fork_exec", no_fork)
    done = processes.run_light(["echo", "spawned"], capture_output=True, text=True, timeout=5)
    assert done.stdout.strip() == "spawned"
