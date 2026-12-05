"""The minute's thread count must not hold Python's lock (a once-a-minute hitch on the user's PC, build 34)."""

import sys

import pytest

from sprigcast.core import pacing

# psutil reads the real system once, when it is first imported. Load it now, before a test here pretends to be
# Windows: imported under a faked "win32" it would remember that and fail on Linux in every later test.
pytest.importorskip("psutil")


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


def test_page_faults_are_read_on_a_mac_and_linux_too(monkeypatch):
    """A Mac log (build 38) had no page-faults line: there they come from getrusage."""
    import resource
    import types

    from sprigcast.core import pacing

    monkeypatch.setattr(pacing.sys, "platform", "darwin")
    counts = iter([(900, 100), (60900, 100)])

    def used(_who):
        minor, major = next(counts)
        return types.SimpleNamespace(ru_minflt=minor, ru_majflt=major)

    monkeypatch.setattr(resource, "getrusage", used)
    monkeypatch.setattr(pacing, "_faults_then", None)
    assert pacing.watch_faults(now=100.0) is None
    assert pacing.watch_faults(now=160.0) == "page faults: 1,000 a second over the last 60 s"


def test_the_font_list_is_read_ahead_off_windows(monkeypatch):
    """The Text pop-up's first open read every font file on the window's thread (857 ms on the Mac, build 38)."""
    from sprigcast.sources import fonts

    fonts.families.cache_clear()
    monkeypatch.setattr(fonts.sys, "platform", "darwin")
    read = []
    monkeypatch.setattr(fonts, "_scanned_fonts", lambda: read.append(1) or [("Nunito", "/f/Nunito.ttf")])
    fonts.warm()
    import time

    for _ in range(100):
        if fonts.families.cache_info().currsize:
            break
        time.sleep(0.01)
    assert read == [1] and "Nunito" in fonts.families()
    fonts.warm()  # already read: nothing more
    assert read == [1]
    fonts.families.cache_clear()
