"""Monitoring ("Hear it", Listen through) on a Mac and on Linux (user 2026-11-30, MacBook on build 28: Listen through
listed only Default and nothing played on the built-in speakers). The engine's playback and PyAudioWPatch are Windows
only, so a Mac plays through Core Audio with sounddevice (PortAudio) and Linux through pacat."""
import sys
import time
import types

import numpy as np

from sprigcast.audio import monitor as monitor_mod
from sprigcast.audio.monitor import Monitor
from sprigcast.sources import audio, pulse


def _fake_sounddevice(played):
    devices = [
        {"name": "MacBook Pro Microphone", "max_input_channels": 1, "max_output_channels": 0, "default_samplerate": 48000},
        {"name": "MacBook Pro Speakers", "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 44100},
        {"name": "BlackHole 2ch", "max_input_channels": 2, "max_output_channels": 2, "default_samplerate": 48000},
    ]

    def query_devices(device=None, kind=None):
        if device is None and kind is None:
            return devices
        return devices[1 if device is None else device]

    class OutputStream:
        def __init__(self, device, samplerate, channels, dtype, blocksize, callback, latency=None):
            played["opened"] = (device, samplerate, channels)
            self.callback, self.channels, self.blocksize, self.active = callback, channels, blocksize, False

        def start(self):
            self.active = True
            out = np.zeros((self.blocksize, self.channels), dtype=np.float32)
            for _ in range(50):  # the card pulls until the mix shows up
                self.callback(out, self.blocksize, None, None)
                if out.any():
                    break
                time.sleep(0.01)
            played["block"] = out.copy()

        def stop(self):
            self.active = False

        def close(self):
            pass

    return types.SimpleNamespace(query_devices=query_devices, OutputStream=OutputStream)


def test_mac_lists_its_speakers_for_listen_through(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", _fake_sounddevice({}))
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    assert audio.list_playback_devices() == ["MacBook Pro Speakers", "BlackHole 2ch"]


def test_mac_monitoring_plays_on_the_default_output_at_its_rate(monkeypatch):
    played = {}
    monkeypatch.setitem(sys.modules, "sounddevice", _fake_sounddevice(played))
    monkeypatch.setattr(monitor_mod, "BACKEND", "coreaudio")
    m = Monitor()
    m.start()
    try:
        deadline = time.monotonic() + 3
        while "opened" not in played and time.monotonic() < deadline:
            time.sleep(0.01)
        while "block" not in played and time.monotonic() < deadline:
            m.write(np.full((480, 2), 0.25, dtype=np.float32))
            time.sleep(0.01)
        assert played["opened"] == (None, 44100, 2)  # resampled from the mixer's 48 kHz to the speakers' own rate
        assert played["block"].any()
        assert m.status == "playing on MacBook Pro Speakers"
    finally:
        m.stop()


def test_mac_named_device_that_is_gone_says_so(monkeypatch):
    monkeypatch.setitem(sys.modules, "sounddevice", _fake_sounddevice({}))
    monkeypatch.setattr(monitor_mod, "BACKEND", "coreaudio")
    m = Monitor("AirPods")
    m.start()
    try:
        deadline = time.monotonic() + 3
        while not m.status.startswith("error") and time.monotonic() < deadline:
            time.sleep(0.01)
        assert m.status == "error: AirPods isn't plugged in"
    finally:
        m.stop()


def test_linux_lists_its_outputs_and_plays_through_pacat(monkeypatch):
    monkeypatch.setattr(pulse, "_pactl", lambda what: [{"name": "alsa_output.pci.analog-stereo",
                                                        "description": "Built-in Audio Analog Stereo"}] if what == "sinks" else [])
    monkeypatch.setattr(audio.sys, "platform", "linux")
    monkeypatch.setattr(pulse.shutil, "which", lambda name: f"/usr/bin/{name}")
    assert audio.list_playback_devices() == ["Built-in Audio Analog Stereo"]

    got = {}

    class FakePacat:
        def __init__(self, args, **_kw):
            got["args"] = args
            self.stdin = self
            self.data = b""

        def write(self, data):
            self.data += data
            got["data"] = self.data

        def flush(self):
            pass

        def close(self):
            pass

        def poll(self):
            return None

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(monitor_mod, "BACKEND", "pulse")
    monkeypatch.setattr(monitor_mod.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(monitor_mod.subprocess, "Popen", FakePacat)
    m = Monitor("Built-in Audio Analog Stereo")
    m.start()
    try:
        deadline = time.monotonic() + 3
        while len(got.get("data", b"")) < 480 * 8 and time.monotonic() < deadline:
            m.write(np.full((480, 2), 0.5, dtype=np.float32))
            time.sleep(0.01)
        assert "--device=alsa_output.pci.analog-stereo" in got["args"] and "--format=float32le" in got["args"]
        assert np.frombuffer(got["data"], dtype=np.float32).max() == 0.5
    finally:
        m.stop()


def test_the_engine_plays_monitoring_on_all_three(monkeypatch):
    """A Mac (AudioQueue) and Linux (PulseAudio) play monitoring in the engine as Windows does (WASAPI); Python's
    Monitor stuttered on a busy Mac. SPRIGCAST_NO_NATIVE_MONITOR=1 keeps Python's."""
    from sprigcast.audio import native_mixer

    mixer = types.SimpleNamespace(native=True)
    for backend in ("coreaudio", "pulse", "wasapi"):
        monkeypatch.setattr(monitor_mod, "BACKEND", backend)
        assert isinstance(native_mixer.make_monitor(mixer), native_mixer.EngineMonitor), backend
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_MONITOR", "1")
    assert isinstance(native_mixer.make_monitor(mixer), Monitor)


def test_linux_hands_the_engine_the_sinks_name(monkeypatch):
    from sprigcast.audio import native_mixer
    from sprigcast.sources import pulse

    monkeypatch.setattr(monitor_mod, "BACKEND", "pulse")
    monkeypatch.setattr(pulse, "find_sink", lambda label: "alsa_output.usb-headset" if label == "Headset" else None)
    assert native_mixer.EngineMonitor(None, "Headset")._engine_device() == "alsa_output.usb-headset"
    assert native_mixer.EngineMonitor(None, None)._engine_device() == ""
