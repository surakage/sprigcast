"""How threads wait for Python's lock while a window is made (core/pacing.py quick_switch_s)."""

from __future__ import annotations

import ctypes
import sys
import threading
import time

import pytest

from sprigcast.core import pacing


def _hold_the_lock(ms: int) -> None:
    """A stretch of code that keeps Python's lock (PyDLL doesn't let go of it)."""
    if sys.platform == "win32":
        ctypes.PyDLL("kernel32").Sleep(ms)
    else:
        ctypes.PyDLL(None).usleep(ms * 1000)


def _cost_of_waiting(switch_s: float) -> float:
    """CPU seconds a thread spends waiting for the lock through about half a second."""
    usual, spent, ready = sys.getswitchinterval(), [], threading.Event()

    def waits():
        ready.set()
        time.sleep(0.05)  # comes back while the lock is held
        spent.append(time.thread_time() - began[0])

    began = [0.0]

    def run():
        began[0] = time.thread_time()
        waits()

    sys.setswitchinterval(switch_s)
    try:
        thread = threading.Thread(target=run)
        thread.start()
        ready.wait()
        _hold_the_lock(600)
        thread.join()
    finally:
        sys.setswitchinterval(usual)
    return spent[0]


def test_waiting_for_the_lock_costs_little():
    """Mikedog151's 4-core PC, then the user's 8-core one: 0.1 ms is no wait at all on Windows, so each waiting thread filled a core."""
    assert _cost_of_waiting(pacing.quick_switch_s()) < 0.15


@pytest.mark.skipif(sys.platform != "win32", reason="Windows cuts the wait to whole milliseconds")
def test_under_a_millisecond_a_waiting_thread_fills_a_core_on_windows():
    """Why quick_switch_s is what it is: when this fails, Python waits properly and it can go."""
    assert _cost_of_waiting(pacing.QUICK_SWITCH_S) > 0.3


def test_windows_hands_over_at_the_usual_pace(monkeypatch):
    monkeypatch.delenv("SPRIGCAST_QUICK_SWITCH", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    assert pacing.quick_switch_s() == 0.001  # however many cores (the user's 8-core PC, SC-CCX7DN)
    monkeypatch.setenv("SPRIGCAST_QUICK_SWITCH", "1")
    assert pacing.quick_switch_s() == pacing.QUICK_SWITCH_S
    monkeypatch.delenv("SPRIGCAST_QUICK_SWITCH")
    monkeypatch.setattr(sys, "platform", "linux")
    assert pacing.quick_switch_s() == pacing.QUICK_SWITCH_S


@pytest.mark.skipif(sys.platform != "win32", reason="Windows cuts the wait to whole milliseconds")
def test_the_windows_thread_gets_its_work_done_among_others():
    """Two threads at work in turns beside it: at 0.1 ms the same work took 20 times as long on Windows."""
    let_go = ctypes.WinDLL("kernel32").GetCurrentThreadId  # as each call into Qt does
    stop = threading.Event()

    def other():
        while not stop.is_set():
            for _ in range(10):
                sum(range(3000))
                let_go()
            time.sleep(0.01)

    usual = sys.getswitchinterval()
    others = [threading.Thread(target=other) for _ in range(2)]
    sys.setswitchinterval(pacing.quick_switch_s())
    try:
        for one in others:
            one.start()
        began = time.perf_counter()
        for _ in range(3000):
            sum(range(500))
            let_go()
        took = time.perf_counter() - began
    finally:
        stop.set()
        for one in others:
            one.join()
        sys.setswitchinterval(usual)
    assert took < 2.0
