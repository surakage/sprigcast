"""core/picture_rate.py: the log says when a preview or a camera gets clearly fewer pictures than it should."""

import logging

import pytest

from sprigcast.core.picture_rate import CameraRate, PreviewRate, Short


def _run(rate, seconds, *, start=0.0, made=30, shown=30, missed=0, ticks=60, wanted=30, keys=frozenset({"horizontal"})):
    """Counts as they come over some seconds; the lines said."""
    said = []
    for s in range(1, seconds + 1):
        now = start + s
        at = rate.__dict__.setdefault("at", {"made": 0, "missed": 0, "ticks": 0})
        at["made"] += made
        at["missed"] += missed
        at["ticks"] += ticks
        for _ in range(shown):
            rate.fetched("horizontal", at["made"])
            rate.shown("horizontal")
        said += rate.look(now, keys, wanted, {"horizontal": at["missed"]}, (now, at["ticks"]), 60)
    return said


def test_a_preview_short_of_pictures_is_said_once_and_when_it_is_over(caplog):
    caplog.set_level(logging.INFO, "sprigcast.core.picture_rate")
    rate = PreviewRate()
    assert _run(rate, 10) == []
    said = _run(rate, 20, start=10, made=14, shown=14, missed=32)
    assert len(said) == 1
    assert said[0].startswith("preview horizontal: 14 pictures a second shown for 5 s, 30 wanted")
    assert "draws 60 frames a second of 60 and made 14" in said[0] and "too busy for one 32 times" in said[0]
    said = _run(rate, 10, start=30)
    assert said == ["preview horizontal: no longer short of pictures, 30 a second now, after 20 s (least 14)"]
    assert caplog.text.count("preview horizontal") == 2


def test_pictures_the_window_does_not_take_are_said_too():
    said = _run(PreviewRate(), 12, made=30, shown=12)
    assert len(said) == 1 and "12 pictures a second shown" in said[0] and "made 30" in said[0]


def test_an_engine_that_draws_too_few_frames_is_said():
    said = _run(PreviewRate(), 12, made=12, shown=12, ticks=12)
    assert len(said) == 1 and "draws 12 frames a second of 60" in said[0]


@pytest.mark.parametrize("how", [
    {"made": 2, "shown": 2},                      # a still bloom has nothing new to show
    {"made": 15, "shown": 15, "wanted": 15},      # eased to 15
    {"made": 30, "shown": 25},                    # a few short
    {"made": 0, "shown": 0, "keys": frozenset()},  # no preview on screen
])
def test_nothing_is_said_when_nothing_is_wrong(how):
    assert _run(PreviewRate(), 30, **how) == []


def test_a_short_dip_says_nothing_and_a_rate_that_comes_and_goes_is_said_once_a_minute():
    short = Short(after_s=5)
    said = [short.feed(10 if 10 <= s < 14 else 30, 30, s) for s in range(30)]
    assert said == [None] * 30
    short, said = Short(after_s=5), []
    for s in range(120):
        said.append(short.feed(10 if s // 10 % 2 else 30, 30, s))
    assert said.count("short") == 2


def test_a_new_pace_starts_the_count_again():
    rate = PreviewRate()
    assert _run(rate, 4, made=4, shown=4, missed=9) == []
    assert _run(rate, 4, start=4, made=4, shown=4, missed=9, wanted=15) == []
    assert len(_run(rate, 9, start=8, made=4, shown=4, missed=9, wanted=15)) == 1


def test_a_camera_that_gives_fewer_than_asked_is_said(caplog):
    caplog.set_level(logging.INFO, "sprigcast.core.picture_rate")
    camera, pictures = CameraRate("camera-1: 'Cam'", 60), 0
    for s in range(1, 61):
        pictures += 23 if 20 < s <= 40 else 60
        camera.look(float(s), pictures)
    lines = [r.getMessage() for r in caplog.records]
    assert len(lines) == 2
    assert lines[0].startswith("camera-1: 'Cam': the camera gives 23 pictures a second, 60 were asked for")
    assert "60 pictures a second again" in lines[1] and "(least 23)" in lines[1]


def test_a_camera_opened_again_counts_from_there():
    camera = CameraRate("camera-1", 30)
    assert camera.look(1.0, 500) is None
    assert camera.look(4.0, 10) is None  # a new player: no rate below nothing
    assert [camera.look(4.0 + s, 10 + 30 * s) for s in range(1, 30)] == [None] * 29


def test_the_switch_says_nothing(monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_FEW_PICTURES_LINE", "1")
    assert not PreviewRate().due(1.0)
    camera = CameraRate("camera-1", 60)
    assert [camera.look(float(s), s) for s in range(40)] == [None] * 40
