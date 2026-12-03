"""The minute's thread count must not hold Python's lock (a once-a-minute hitch on the user's PC, build 34)."""

import sys

from sprigcast.core import pacing


def test_thread_census_uses_the_windows_count_when_it_answers(monkeypatch):
    monkeypatch.setattr(pacing.sys, "platform", "win32")
    monkeypatch.setattr(pacing, "_windows_thread_count", lambda: 77)
    total, kinds = pacing.thread_census()
    assert total == 77 and sum(kinds.values()) >= 1


def test_thread_census_falls_back_when_windows_does_not_answer(monkeypatch):
    monkeypatch.setattr(pacing.sys, "platform", "win32")
    monkeypatch.setattr(pacing, "_windows_thread_count", lambda: None)
    total, kinds = pacing.thread_census()
    assert total >= sum(kinds.values()) >= 1


def test_the_windows_count_is_none_off_windows():
    if sys.platform != "win32":
        assert pacing._windows_thread_count() is None


def test_page_faults_are_logged_once_a_minute_on_windows(monkeypatch):
    import types

    from sprigcast.core import pacing

    monkeypatch.setattr(pacing.sys, "platform", "win32")
    counts = iter([1000, 61000])
    fake = types.SimpleNamespace(Process=lambda: types.SimpleNamespace(
        memory_info=lambda: types.SimpleNamespace(num_page_faults=next(counts))))
    monkeypatch.setitem(__import__("sys").modules, "psutil", fake)
    monkeypatch.setattr(pacing, "_faults_then", None)
    assert pacing.watch_faults(now=100.0) is None  # the first reading only starts the count
    assert pacing.watch_faults(now=160.0) == "page faults: 1,000 a second over the last 60 s"
