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


def test_a_screen_that_only_blinks_says_where(caplog):
    """A text cursor blinking on a screen that looks still (Lichen, build 17 on Linux): the line says where."""
    import numpy as np

    from sprigcast.core.mailbox import FrameRing

    caplog.set_level(logging.INFO)
    ring, rate = FrameRing(), CaptureRate("screen", "shared by the desktop (Wayland)", 60, now=0.0)
    still = np.zeros((720, 1280, 4), np.uint8)
    blink = still.copy()
    blink[199:220, 989] = 255
    assert ring.changed(still) is None  # nothing before it
    ring.put_new(still, 0.0)
    assert ring.changed(still) is None and ring.changed(blink) == (989, 199, 1, 21)
    assert ring.changed(still[:40]) is None  # another size
    rate.feed(0, now=0.0)
    assert not rate.wants_change(9.0) and rate.wants_change(10.0)
    rate.changed((0, 0, 1280, 720), 1280, 720, now=10.0)
    rate.changed(ring.changed(blink), 1280, 720, now=20.0)
    line = rate.feed(120, now=60.0)
    assert line.endswith("1 of 2 new ones looked at changed in one small spot only (the last 1x21 at 989,199)")
    assert "small spot" not in rate.feed(240, now=700.0)  # counted anew
