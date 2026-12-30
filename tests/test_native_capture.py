"""Sound capture in the engine (native/core/src/capture.cpp): a device read on a thread of the engine's own and
pushed straight into the mix. Without a sound card the test tone stands in for a microphone; a device the engine
can't find goes back to Python's capture."""

from __future__ import annotations

import time

import numpy as np
import pytest
from test_native_media import player_lib  # noqa: F401 (builds or finds the engine's media library)

from sprigcast import sprigcore
from sprigcast.audio import native_mixer
from sprigcast.audio.native_mixer import NativeMixer


def _wait(check, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.02)
    return check()


def test_the_test_tone_is_pushed_into_the_mix(player_lib):  # noqa: F811
    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        sound = mixer.add_source(tracks=("stream",))
        tap = mixer.add_tap([0])
        capture = mixer.capture(sound, sprigcore.CAPTURE_TEST_TONE)
        assert _wait(lambda: capture.stats()["frames"] >= 2 * sprigcore.MIXER_BLOCK)
        st = capture.stats()
        assert st["state"] == "capturing" and st["device"] == sprigcore.CAPTURE_TEST_TONE and st["rate"] == 48000
        mixer.tick(1)
        _, data, _ = mixer.take(tap, 1)
        assert 0.2 < float(np.abs(data[0]).max()) <= 0.26  # the 0.25 tone, straight from the capture thread
        capture.close()
        assert capture.stats()["state"] == "closed"
    finally:
        mixer.close()


def test_closing_the_mixer_ends_its_captures_first(player_lib):  # noqa: F811
    mixer = sprigcore.SoundMixer(clocked=True)
    sound = mixer.add_source(tracks=("stream",))
    capture = mixer.capture(sound, sprigcore.CAPTURE_TEST_TONE)
    assert _wait(lambda: capture.stats()["frames"] > 0)
    mixer.close()  # would push into a freed mixer if the capture still ran
    assert capture.stats()["state"] == "closed"


class _Mic:
    """A microphone source as the native mixer sees it (sources/audio.py _WasapiSource)."""

    def __init__(self, device):
        self.id, self.settings, self.gain, self.status = "mic", {"tracks": ["stream"]}, 1.0, "starting"
        self.device, self.handed = device, []
        self.pushed = 0

    def native_capture(self):
        return (self.device, False)

    def engine_captures(self, on):
        self._engine_has_it = on
        self.handed.append(on)

    def read_block(self, n):
        self.pushed += 1
        return np.zeros((n, 2), np.float32)


def test_a_microphone_is_read_by_the_engine_and_never_pushed_from_python(player_lib, monkeypatch):  # noqa: F811
    monkeypatch.setattr(native_mixer, "source_tracks", lambda s: ("stream",))
    m = NativeMixer(lambda levels: None, clocked=False)
    try:
        mic = _Mic(sprigcore.CAPTURE_TEST_TONE)
        m.set_sources([mic])
        m.tick()
        assert mic.handed == [True]
        sound = next(iter(m._known.values()))
        assert sound.capture is not None
        for _ in range(5):
            m.tick()
        assert mic.pushed == 0  # Python's capture is closed; the engine pushes
        assert _wait(lambda: sound.capture.stats()["frames"] > 0)
        m._watch_captures(m._sounds)
        assert mic.status == f"capturing {sprigcore.CAPTURE_TEST_TONE}"
        mic.audio_chain = object()  # a filter: Python makes its sound again
        m.tick()
        assert mic.handed == [True, False] and sound.capture is None
    finally:
        m.stop()


def test_a_microphone_that_leaves_is_not_opened_by_python_on_its_way_out(player_lib, monkeypatch):  # noqa: F811
    """Dew, 0.7 test build 13: at every garden change each desktop sound and App Sound that was leaving was handed back
    to Python, which could open its device just to close it."""
    monkeypatch.setattr(native_mixer, "source_tracks", lambda s: ("stream",))
    m = NativeMixer(lambda levels: None, clocked=False)
    try:
        mic = _Mic(sprigcore.CAPTURE_TEST_TONE)
        m.set_sources([mic])
        m.tick()
        capture = next(iter(m._known.values())).capture
        m.set_sources([])
        m.tick()
        assert not m._known and mic.handed == [True] and capture.stats()["state"] == "closed"
        monkeypatch.setenv("SPRIGCAST_NO_NATIVE_CAPTURE", "1")  # the same one back, and now Python has to read it
        m.set_sources([mic])
        m.tick()
        assert mic.handed == [True, False] and mic.pushed >= 1
    finally:
        m.stop()


def test_a_device_the_engine_cant_find_goes_back_to_python(player_lib, monkeypatch):  # noqa: F811
    monkeypatch.setattr(native_mixer, "source_tracks", lambda s: ("stream",))
    monkeypatch.setattr(native_mixer, "CAPTURE_GIVE_UP_S", 0.0)
    m = NativeMixer(lambda levels: None, clocked=False)
    try:
        mic = _Mic("Microphone (no such device)")  # off Windows: "sound capture needs Windows"
        m.set_sources([mic])
        m.tick()
        sound = next(iter(m._known.values()))
        assert _wait(lambda: sound.capture.stats()["state"] in ("not found", "failed"))
        m._watch_captures(m._sounds)
        assert sound.capture is None and mic.handed == [True, False]
        m.tick()
        assert sound.capture is None and mic.pushed >= 1  # not tried again for this device: Python captures it
    finally:
        m.stop()


@pytest.mark.parametrize("off", ["SPRIGCAST_NO_NATIVE_CAPTURE"])
def test_the_switch_keeps_pythons_capture(player_lib, monkeypatch, off):  # noqa: F811
    monkeypatch.setenv(off, "1")
    monkeypatch.setattr(native_mixer, "source_tracks", lambda s: ("stream",))
    m = NativeMixer(lambda levels: None, clocked=False)
    try:
        mic = _Mic(sprigcore.CAPTURE_TEST_TONE)
        m.set_sources([mic])
        m.tick()
        assert mic.handed == [] and mic.pushed == 1
    finally:
        m.stop()


def test_which_side_captures_is_logged_with_why(player_lib, monkeypatch, caplog):  # noqa: F811
    import logging

    from sprigcast.core.filters import AudioChain

    monkeypatch.setattr(native_mixer, "source_tracks", lambda s: ("stream",))
    monkeypatch.setattr(sprigcore, "sound_filters_ready", lambda: False)  # FFmpeg's filters in Python only, as before
    m = NativeMixer(lambda levels: None, clocked=False)
    try:
        mic = _Mic(sprigcore.CAPTURE_TEST_TONE)
        with caplog.at_level(logging.INFO, logger="sprigcast.audio.native_mixer"):
            m.set_sources([mic])
            m.tick()
            m.tick()
            from types import SimpleNamespace

            mic.audio_chain = AudioChain([SimpleNamespace(id="f", kind="low_cut", enabled=True, settings={})])
            m.tick()
        lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("sound mic:")]
        assert lines == [f"sound mic: the engine captures {sprigcore.CAPTURE_TEST_TONE}",
                         "sound mic: Python captures it: it has filters only Python has (LowCut)"]
    finally:
        m._engine.close()


def _pulse_up() -> bool:
    import shutil
    import subprocess
    import sys

    if not sys.platform.startswith("linux") or shutil.which("pactl") is None:
        return False
    return subprocess.run(["pactl", "info"], capture_output=True, timeout=5).returncode == 0


needs_pulse = pytest.mark.skipif(not _pulse_up(), reason="a PulseAudio or PipeWire server")


@needs_pulse
def test_linux_reads_a_pulse_source_itself(player_lib):  # noqa: F811
    """A Linux mic through PulseAudio's simple API on the engine's thread: no parec, no Python reader."""
    import subprocess

    names = subprocess.run(["pactl", "list", "short", "sources"], capture_output=True, text=True).stdout
    if "\ttone\t" not in names:
        pytest.skip("needs the sine source: pactl load-module module-sine-source source_name=tone")
    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        sound = mixer.add_source(tracks=("stream",))
        capture = mixer.capture(sound, "tone")
        assert _wait(lambda: capture.stats()["frames"] >= 48000 // 2, 5.0), capture.stats()
        st = capture.stats()
        assert st["state"] == "capturing" and st["rate"] == 48000
        tap = mixer.add_tap([0])
        mixer.tick(4)
        _, data, _ = mixer.take(tap, 4)
        assert float(np.abs(data).max()) > 0.01  # the sine came through
        capture.close()
    finally:
        mixer.close()


@needs_pulse
def test_linux_desktop_sound_is_the_default_monitor(player_lib):  # noqa: F811
    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        sound = mixer.add_source(tracks=("stream",))
        capture = mixer.capture(sound, "", True)
        assert _wait(lambda: capture.stats()["state"] == "capturing", 5.0), capture.stats()
        capture.close()
    finally:
        mixer.close()


@needs_pulse
def test_linux_a_missing_source_is_not_found(player_lib):  # noqa: F811
    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        sound = mixer.add_source(tracks=("stream",))
        capture = mixer.capture(sound, "no_such_source_here")
        assert _wait(lambda: capture.stats()["state"] == "not found", 5.0), capture.stats()
        capture.close()
    finally:
        mixer.close()


@pytest.mark.parametrize(("platform", "loopback", "reads"), [
    ("win32", False, True), ("win32", True, True), ("linux", False, True), ("linux", True, True),
    ("darwin", False, True), ("darwin", True, False)])
def test_which_sound_devices_the_engine_reads(monkeypatch, platform, loopback, reads):
    from sprigcast.sources import audio

    monkeypatch.setattr(audio.sys, "platform", platform)
    source = audio.DesktopAudioSource.__new__(audio.DesktopAudioSource) if loopback else \
        audio.MicSource.__new__(audio.MicSource)
    source.settings = {"device": audio.DEFAULT}
    assert source.engine_reads_here is reads
    if reads:
        assert audio._WasapiSource.native_capture(source) == ("", loopback)


def test_linux_hands_the_engine_pulses_name_for_the_saved_label(monkeypatch):
    from sprigcast.sources import audio, pulse

    monkeypatch.setattr(audio.sys, "platform", "linux")
    monkeypatch.setattr(pulse, "find", lambda label: "alsa_input.usb-Mic" if label == "USB Mic" else None)
    mic = audio.MicSource.__new__(audio.MicSource)
    mic.settings = {"device": "USB Mic"}
    assert mic.native_capture() == ("alsa_input.usb-Mic", False)
    mic.settings = {"device": "Unplugged Mic"}
    assert mic.native_capture() == ("Unplugged Mic", False)  # the engine says not found; Python takes over


# A stand-in for the Mac's desktop sound helper (packaging/unix/mac_desktop_audio.m): its format line on stderr,
# then float stereo on stdout until its stdin closes; argv decides the rate, the exit code and a level.
FAKE_HELPER = r"""#!{python}
import sys, os, struct, time, select
args = sys.argv[1:]
rate = int(args[args.index("--rate") + 1]) if "--rate" in args else 48000
level = float(args[args.index("--level") + 1]) if "--level" in args else 0.25
if "--exit" in args:
    sys.stderr.write("macOS said no\n"); sys.stderr.flush(); sys.exit(int(args[args.index("--exit") + 1]))
with open(os.environ["SC_FAKE_HELPER_ARGS"], "a") as f:
    f.write(" ".join(args) + "\n")
sys.stderr.write(f"format {rate} 2\n"); sys.stderr.flush()
piece = struct.pack("<f", level) * (2 * rate // 100)
next_at = time.monotonic()
while True:
    if select.select([sys.stdin], [], [], 0)[0] and not sys.stdin.buffer.read1(1):
        break  # stdin closed: SprigCast is done with it
    try:
        sys.stdout.buffer.write(piece); sys.stdout.buffer.flush()
    except BrokenPipeError:
        break
    next_at += 0.01
    time.sleep(max(0.0, next_at - time.monotonic()))
"""


@pytest.fixture
def fake_helper(tmp_path, monkeypatch):
    import sys

    path = tmp_path / "SprigCastDesktopAudio"
    path.write_text(FAKE_HELPER.replace("{python}", sys.executable))
    path.chmod(0o755)
    monkeypatch.setenv("SC_FAKE_HELPER_ARGS", str(tmp_path / "args.txt"))
    return path


def _helper_device(path, *args):
    return "\t".join(["helper", str(path), *args])


@pytest.mark.skipif(__import__("sys").platform == "win32", reason="the Mac's helper (any POSIX system runs it)")
@pytest.mark.parametrize("rate", [48000, 44100])
def test_the_macs_desktop_sound_helper_is_run_and_heard_by_the_engine(player_lib, fake_helper, rate):  # noqa: F811
    """Engine list item 6: the helper's sound goes straight into the mix (Python copied every 21 ms piece through
    a reader thread, numpy and soxr). A 44.1 kHz Mac output is turned into 48 kHz."""
    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        sound = mixer.add_source(tracks=("stream",))
        tap = mixer.add_tap([0])
        capture = mixer.capture(sound, _helper_device(fake_helper, "--exclude-pid", "123", "--rate", str(rate)),
                                sprigcore.OTHERS)
        assert _wait(lambda: capture.stats()["frames"] >= 4 * sprigcore.MIXER_BLOCK, 5)
        st = capture.stats()
        assert st["state"] == "capturing" and st["rate"] == rate and "without SprigCast" in st["device"]
        mixer.tick(1)
        _, data, _ = mixer.take(tap, 1)
        assert 0.2 < float(np.abs(data[0]).max()) <= 0.26
        capture.close()
        assert capture.stats()["state"] == "closed"
    finally:
        mixer.close()
    import os

    args = open(os.environ["SC_FAKE_HELPER_ARGS"]).read().split("\n")[0]
    assert args.startswith("--exclude-pid 123")


@pytest.mark.skipif(__import__("sys").platform == "win32", reason="the Mac's helper (any POSIX system runs it)")
@pytest.mark.parametrize(("code", "said"), [(2, "macOS 14.2"), (3, "refused")])
def test_a_helper_that_cant_tap_says_why(player_lib, fake_helper, code, said):  # noqa: F811
    mixer = sprigcore.SoundMixer(clocked=False)
    try:
        sound = mixer.add_source(tracks=("stream",))
        capture = mixer.capture(sound, _helper_device(fake_helper, "--exit", str(code)), sprigcore.OTHERS)
        assert _wait(lambda: capture.stats()["state"] == "failed", 5)
        assert said in capture.stats()["error"] and not capture.stats()["frames"]
        capture.close()
    finally:
        mixer.close()


@pytest.mark.skipif(__import__("sys").platform == "win32", reason="the Mac's helper (any POSIX system runs it)")
def test_a_macs_desktop_sound_is_run_by_the_engine_and_a_new_left_out_list_starts_it_again(
        player_lib, fake_helper, monkeypatch):  # noqa: F811
    import os
    import types

    monkeypatch.setattr(native_mixer, "source_tracks", lambda s: ("stream",))
    monkeypatch.setattr(native_mixer, "sys", types.SimpleNamespace(platform="darwin"))
    m = NativeMixer(lambda levels: None, clocked=False)
    try:
        desk = _Mic(_helper_device(fake_helper, "--exclude-pid", "1"))
        desk.leaves_out_sprigcast = True
        desk.native_capture = lambda: (desk.device, sprigcore.OTHERS)
        m.set_sources([desk])
        m.tick()
        assert desk.handed == [True]
        sound = next(iter(m._known.values()))
        assert _wait(lambda: sound.capture.stats()["frames"] > 0, 5)
        first = sound.capture
        desk.device = _helper_device(fake_helper, "--exclude-pid", "1", "--exclude-pid", "2")
        m.tick()
        assert sound.capture is not first and False not in desk.handed  # started again, never handed back
        assert _wait(lambda: len(open(os.environ["SC_FAKE_HELPER_ARGS"]).read().splitlines()) == 2, 5)
        m._watch_captures(m._sounds)
        assert _wait(lambda: sound.capture.stats()["state"] == "capturing", 5)
        m._watch_captures(m._sounds)
        assert desk.status == "capturing the Mac's sound without SprigCast"
    finally:
        m.stop()


def test_low_delay_monitoring_hands_a_captures_sound_straight_to_its_playback(player_lib):  # noqa: F811
    """Creator list M3 (instruments): the capture's sound goes straight to a playback of its own, not through the
    mix's 21 ms blocks, 120 ms queue and 50 ms card buffer; at most 20 ms waits there. Closing the playback first
    lets go of the capture (no sound handed to a closed playback)."""
    mixer = sprigcore.SoundMixer(clocked=True)
    try:
        sound = mixer.add_source(tracks=("stream",))
        capture = mixer.capture(sound, sprigcore.CAPTURE_TEST_TONE)
        direct = sprigcore.open_direct_playback(sprigcore.PLAYBACK_TEST_SINK)
        capture.direct(direct, 0.5)
        assert _wait(lambda: direct.stats()["state"] == "playing")
        time.sleep(1.0)
        st = direct.stats()
        assert st["frames"] >= 40000 and st["rate"] == 48000, st
        assert st["dropped"] < 2400, st  # 0.05 s at most over a second: it keeps up
        direct.close()
        assert capture.__dict__.get("_direct") is None
        assert _wait(lambda: capture.stats()["frames"] > 0)  # the capture goes on into the mix
        capture.close()
    finally:
        mixer.close()


def test_a_monitored_instrument_with_low_delay_is_heard_straight_from_its_capture(player_lib, monkeypatch):  # noqa: F811
    """settings "monitor_low_delay": the engine-captured sound gets a playback of its own on the monitor device, and
    leaves the monitor mix meanwhile (not heard twice); turned off, it's heard through the mix again."""
    monkeypatch.setattr(native_mixer, "source_tracks", lambda s: ("stream",))
    m = NativeMixer(lambda levels: None, clocked=False)
    monitor = native_mixer.EngineMonitor(m, sprigcore.PLAYBACK_TEST_SINK)
    try:
        m.add_monitor_tap(monitor.write if hasattr(monitor, "write") else monitor)
        mic = _Mic(sprigcore.CAPTURE_TEST_TONE)
        mic.settings = {"tracks": ["stream"], "monitor": True, "monitor_low_delay": True}
        m.set_sources([mic])
        m.tick()
        m.tick()
        sound = next(iter(m._known.values()))
        assert sound.capture is not None and sound.direct is not None
        assert dict(sound.settings)["monitor"] is False  # left out of the monitor mix
        assert _wait(lambda: sound.direct.stats()["state"] == "playing")
        assert _wait(lambda: sound.direct.stats()["frames"] > 4800)
        mic.settings = {"tracks": ["stream"], "monitor": True}
        m.tick()
        m.tick()
        assert sound.direct is None and dict(sound.settings)["monitor"] is True
    finally:
        m.stop()
        monitor.stop()
