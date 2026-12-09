"""Row 121 (user's MacBook Pro, build 26): FFmpeg's AVFoundation input answers a read before the next frame with
EAGAIN. Taken as fatal, the built-in camera said "unplugged" every 3 s and the mic restarted every 2 s."""

import errno

import pytest

from sprigcast.sources import avfoundation


class Container:
    """demux() raises EAGAIN `waits` times before each packet, like the Mac's camera and mic between frames."""

    def __init__(self, packets, waits=3, error=None):
        self.left, self.waits, self.error = list(packets), waits, error

    def demux(self, _stream):
        while self.left:
            for _ in range(self.waits):
                self.waits -= 1
                raise self.error or BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable")
            self.waits = 3
            yield self.left.pop(0)


def test_nothing_yet_is_waited_through(monkeypatch):
    monkeypatch.setattr(avfoundation.time, "sleep", lambda _s: None)
    got = list(avfoundation.packets(Container(["a", "b", "c"]), None, lambda: False))
    assert got == ["a", "b", "c"]


def test_pyav_s_own_eagain_counts_too(monkeypatch):
    av = pytest.importorskip("av")
    monkeypatch.setattr(avfoundation.time, "sleep", lambda _s: None)
    error = av.error.BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable", "none:default")
    assert list(avfoundation.packets(Container(["a"], error=error), None, lambda: False)) == ["a"]


def test_a_device_with_nothing_for_seconds_is_gone(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(avfoundation.time, "monotonic", lambda: clock[0])

    def nap(_s):
        clock[0] += 1.0

    monkeypatch.setattr(avfoundation.time, "sleep", nap)
    with pytest.raises(BlockingIOError):
        list(avfoundation.packets(Container(["a"], waits=100), None, lambda: False, give_up_s=3))


def test_a_real_error_still_ends_it(monkeypatch):
    with pytest.raises(OSError, match="gone"):
        list(avfoundation.packets(Container(["a"], error=OSError(errno.EIO, "gone")), None, lambda: False))


def test_stopping_ends_it_while_waiting(monkeypatch):
    calls = []
    monkeypatch.setattr(avfoundation.time, "sleep", lambda _s: calls.append(1))
    assert list(avfoundation.packets(Container(["a"], waits=100), None, lambda: len(calls) >= 2)) == []


def test_a_refused_phone_screen_ask_is_tried_again_later(monkeypatch):
    """Maple (0.6 build 3): a failed ask to list iPhone screens was never tried again that run."""
    import ctypes

    from sprigcast.sources import avfoundation

    monkeypatch.setattr(avfoundation, "sys", type("S", (), {"platform": "darwin"}))
    monkeypatch.setattr(avfoundation, "_allowed", False)
    monkeypatch.setattr(avfoundation, "_allow_tried", float("-inf"))

    def no_framework(*_a, **_k):
        raise OSError("no CoreMediaIO here")

    monkeypatch.setattr(ctypes, "CDLL", no_framework)
    clock = [100.0]
    monkeypatch.setattr(avfoundation.time, "monotonic", lambda: clock[0])
    assert avfoundation.allow_phone_screens() is False and avfoundation._allow_tried == 100.0
    clock[0] = 110.0
    assert avfoundation.allow_phone_screens() is False and avfoundation._allow_tried == 100.0  # not yet
    clock[0] = 100.0 + avfoundation.ALLOW_RETRY_S + 1
    avfoundation.allow_phone_screens()
    assert avfoundation._allow_tried == clock[0]  # asked again
