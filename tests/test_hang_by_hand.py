"""Hang switched on by hand in the Filters window flips back after its time (Dew's row 105)."""

import pytest

from sprigcast.core import filters


@pytest.fixture(autouse=True)
def _hang_loaded():
    """Flip (was Hang) for each test, forgotten after: loaded straight in it stayed for every later test."""
    from sprigcast import effects

    effects.load("hang")
    yield
    effects.unload("hang")
from sprigcast.core.scene import Filter as SourceFilter


def test_a_hang_switched_on_by_hand_flips_back(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(filters.time, "time", lambda: now[0])
    flt = SourceFilter(id="h1", kind="hang", name="Hang", settings={"how": "upside_down", "seconds": 30.0})
    assert filters.video_effects([flt]).tilt[0] == 180.0  # upside down
    now[0] += 31
    assert filters.video_effects([flt]).tilt[0] == 0.0  # flipped back by itself
    flt.enabled = False
    filters.video_effects([flt])
    flt.enabled = True  # switched on again: hangs again for its time
    assert filters.video_effects([flt]).tilt[0] == 180.0
    forever = SourceFilter(id="h2", kind="hang", name="Hang", settings={"how": "upside_down", "seconds": 0.0})
    now[0] += 10_000
    assert filters.video_effects([forever]).tilt[0] == 180.0  # 0 s: until switched off


def test_the_window_switches_a_hand_hang_off_once_its_time_is_up(monkeypatch):
    """Ubuntu test PC, build 25, row 105: still upside down at 37 s of 30. The picture changes only when the engine
    is handed new filters, so the window switches the filter off (found by id: the engine draws from a copy)."""
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    now = [5000.0]
    monkeypatch.setattr(filters.time, "time", lambda: now[0])
    filters._hand_hung.clear()
    mine = SourceFilter(id="h9", kind="hang", name="Hang", settings={"how": "upside_down", "seconds": 30.0})
    redeemed = SourceFilter(id="h8", kind="hang", name="Hang", settings={"how": "both", "until": 0})
    copy = mine.model_copy(deep=True)
    filters.video_effects([copy])  # the engine draws its copy: the time starts
    calls = []
    window = SimpleNamespace(
        collection=SimpleNamespace(sources=[SimpleNamespace(filters=[mine, redeemed])], scenes=[]),
        _changed=lambda: calls.append("changed"), _refresh_sources=lambda: calls.append("refresh"))
    MainWindow._flip_back_hand_hangs(window)
    assert mine.enabled and calls == []  # not yet
    now[0] += 31
    MainWindow._flip_back_hand_hangs(window)
    assert not mine.enabled and redeemed.enabled and calls == ["changed", "refresh"]
    MainWindow._flip_back_hand_hangs(window)
    assert calls == ["changed", "refresh"]  # handed out once
