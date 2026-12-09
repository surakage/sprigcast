"""Phone Screen (USB) sleeps while no bloom on screen shows it (user rule: nothing uses resources when it isn't shown;
Dew, Test Garden 0.6 build 5: it kept recording over the cable while another bloom was on air)."""

import threading
import time

from sprigcast.sources import android_screen


def _leaf(monkeypatch):
    runs = []

    def run(self):
        runs.append(self)
        self._stop.wait()

    monkeypatch.setattr(android_screen.AndroidScreenSource, "_run", run)
    leaf = android_screen.AndroidScreenSource("phone", dict(android_screen.DEFAULTS))
    return leaf, runs


def _settle(leaf):
    for _ in range(200):
        resting = leaf._resting
        if resting is None:
            return
        resting.join(0.05)
    raise AssertionError("sleep/wake never finished")


def test_a_hidden_phone_screen_stops_reading_and_starts_again_when_shown(monkeypatch):
    leaf, runs = _leaf(monkeypatch)
    assert leaf.sleeps
    leaf.start()
    assert leaf._thread.is_alive()
    began = time.perf_counter()
    leaf.sleep()
    assert time.perf_counter() - began < 0.05  # the render thread doesn't wait for it
    _settle(leaf)
    assert leaf._thread is None and "paused" in leaf.status
    leaf.wake()
    _settle(leaf)
    assert leaf._thread is not None and leaf._thread.is_alive() and len(runs) == 2
    leaf.stop()


def test_quick_sleep_and_wake_end_as_last_asked_and_a_removed_leaf_stays_stopped(monkeypatch):
    leaf, _runs = _leaf(monkeypatch)
    leaf.start()
    for _ in range(5):
        leaf.sleep()
        leaf.wake()
    _settle(leaf)
    assert leaf._thread is not None and leaf._thread.is_alive()  # awake, as last asked
    leaf.sleep()
    leaf.wake()
    leaf.stop()  # removed while waking
    _settle(leaf)
    assert leaf._thread is None
    assert not [t for t in threading.enumerate() if t.name == "android-phone" and t.is_alive()]
