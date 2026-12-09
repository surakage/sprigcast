"""Mac and Linux: a new mic or desktop sound gives the engine a moment to take its device before Python opens its own
reader (Lichen, 0.6 test build 3: the start-up log said "capturing ... through pw-record" just before the engine took
over)."""

import sys
import time

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the Linux reader (pulse.Parec)")


class _FakeParec:
    opened: list = []

    def __init__(self, ring, source_id, device=None):
        self.tool, self.alive, self.error = "pw-record", True, None
        _FakeParec.opened.append(time.monotonic())

    def close(self):
        self.alive = False


@pytest.fixture
def fake_pulse(monkeypatch):
    from sprigcast import sprigcore
    from sprigcast.sources import audio, pulse

    _FakeParec.opened = []
    monkeypatch.delenv("SPRIGCAST_NO_NATIVE_CAPTURE", raising=False)
    monkeypatch.setattr(pulse, "available", lambda: True)
    monkeypatch.setattr(pulse, "Parec", _FakeParec)
    monkeypatch.setattr(sprigcore, "native_parts", lambda: True)
    monkeypatch.setattr(audio, "ENGINE_FIRST_WAIT", 0.6)
    return audio


def test_python_never_opens_the_device_the_engine_takes_at_start(fake_pulse):
    source = fake_pulse.MicSource("mic", {})
    source.start()
    try:
        time.sleep(0.1)
        source.engine_captures(True)  # the mixer's first look at it
        time.sleep(1.0)
        assert _FakeParec.opened == []
    finally:
        source.stop()


def test_python_opens_it_after_the_wait_when_the_engine_does_not(fake_pulse):
    source = fake_pulse.MicSource("mic", {})
    began = time.monotonic()
    source.start()
    try:
        deadline = began + 3
        while not _FakeParec.opened and time.monotonic() < deadline:
            time.sleep(0.02)
        assert _FakeParec.opened and _FakeParec.opened[0] - began >= 0.5
    finally:
        source.stop()


def test_no_wait_when_the_engine_capture_is_switched_off(fake_pulse, monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_CAPTURE", "1")
    source = fake_pulse.MicSource("mic", {})
    began = time.monotonic()
    source.start()
    try:
        deadline = began + 2
        while not _FakeParec.opened and time.monotonic() < deadline:
            time.sleep(0.01)
        assert _FakeParec.opened and _FakeParec.opened[0] - began < 0.4
    finally:
        source.stop()
