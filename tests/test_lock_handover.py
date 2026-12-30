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


def test_waiting_for_the_lock_costs_little_on_a_pc_with_few_cores():
    """Mikedog151's 4-core PC: 0.1 ms is no wait at all on Windows, so each waiting thread filled a core."""
    assert _cost_of_waiting(pacing.quick_switch_s(4)) < 0.15


@pytest.mark.skipif(sys.platform != "win32", reason="Windows cuts the wait to whole milliseconds")
def test_under_a_millisecond_a_waiting_thread_fills_a_core_on_windows():
    """Why quick_switch_s is what it is: when this fails, Python waits properly and it can go."""
    assert _cost_of_waiting(pacing.QUICK_SWITCH_S) > 0.3


def test_only_a_windows_pc_with_few_cores_hands_over_at_the_usual_pace(monkeypatch):
    monkeypatch.delenv("SPRIGCAST_QUICK_SWITCH", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    assert pacing.quick_switch_s(4) == 0.001 and pacing.quick_switch_s(16) == pacing.QUICK_SWITCH_S
    monkeypatch.setenv("SPRIGCAST_QUICK_SWITCH", "1")
    assert pacing.quick_switch_s(4) == pacing.QUICK_SWITCH_S
    monkeypatch.delenv("SPRIGCAST_QUICK_SWITCH")
    monkeypatch.setattr(sys, "platform", "linux")
    assert pacing.quick_switch_s(4) == pacing.QUICK_SWITCH_S
