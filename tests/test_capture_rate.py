"""The capture rate line (sources/capture.py CaptureRate): how many new pictures a game or window capture delivers a
second, said after the first minute and then every 10 minutes (Dew, build 16: nothing told whether a game looked
smooth on stream)."""

from __future__ import annotations

import logging

from sprigcast.sources.capture import CaptureRate


def test_the_rate_is_said_after_a_minute_then_every_ten(caplog):
    caplog.set_level(logging.INFO, logger="sprigcast.sources.capture")
    rate = CaptureRate("game", "captured by the capture helper (game capture, a window, Windows Graphics Capture)",
                       60, now=0.0)
    lines, frames = [], 0
    for second in range(1300):
        frames += 144 if second < 600 else 30  # a 144 fps game, then a menu at 30
        got = rate.feed(frames, now=float(second))
        if got:
            lines.append((second, got))
    assert [s for s, _ in lines] == [60, 660, 1260]  # the first minute, then every 10 minutes
    assert "144.0 new pictures a second" in lines[0][1] and "each shown about 0.4 times" in lines[0][1]
    assert "least 30.0" in lines[1][1] and "most 144.0" in lines[1][1]
    assert any("capture: game: the last 1 min" in r.getMessage() for r in caplog.records)


def test_a_still_window_and_a_new_capture(monkeypatch):
    rate = CaptureRate("win", "captured by the engine", 60, now=0.0)
    rate.feed(500, now=0.0)
    assert "nothing new" in rate.feed(500, now=61.0)
    assert rate.feed(3, now=62.0) is None  # a new capture counts from 0: started over, nothing said
    monkeypatch.setenv("SPRIGCAST_NO_CAPTURE_RATE_LINE", "1")
    quiet = CaptureRate("win", "captured by the engine", 60, now=0.0)
    quiet.feed(0, now=0.0)
    assert quiet.feed(6000, now=61.0) is None
