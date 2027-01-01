"""Row 143 (Dew's Ubuntu 24.04 PC, build 29): stock Ubuntu runs PipeWire without pulseaudio-utils, and SprigCast
had no sound at all. PipeWire's own pw-dump, pw-record and pw-play do the same jobs there."""

from __future__ import annotations

import json
import subprocess

from sprigcast.sources import pulse

DUMP = [
    {"id": 40, "type": "PipeWire:Interface:Node", "info": {"props": {
        "media.class": "Audio/Source", "node.name": "alsa_input.usb-mic", "node.description": "USB Mic",
        "object.serial": "41"}}},
    {"id": 50, "type": "PipeWire:Interface:Node", "info": {"props": {
        "media.class": "Audio/Sink", "node.name": "alsa_output.speakers", "node.description": "Speakers",
        "object.serial": "51"}}},
    {"id": 60, "type": "PipeWire:Interface:Node", "info": {"props": {
        "media.class": "Stream/Output/Audio", "node.name": "Firefox", "application.process.id": "1234",
        "application.process.binary": "firefox", "object.serial": "61"}}},
    {"id": 70, "type": "PipeWire:Interface:Link", "info": {}},
]


def _pipewire(monkeypatch):
    monkeypatch.setattr(pulse.shutil, "which", lambda tool: None if tool in ("pactl", "parec") else f"/usr/bin/{tool}")
    monkeypatch.setattr(pulse.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps(DUMP)
                                                                                             .encode(), b""))
    pulse._cached.clear()
    monkeypatch.setattr(pulse, "_raw", [True])


def test_pipewire_alone_lists_mics_outputs_and_apps(monkeypatch):
    _pipewire(monkeypatch)
    assert pulse.tools() == "pipewire" and pulse.available()
    assert pulse.sources() == [{"name": "alsa_input.usb-mic", "label": "USB Mic", "monitor": False},
                               {"name": "alsa_output.speakers.monitor", "label": "Monitor of Speakers", "monitor": True}]
    assert pulse.sinks() == [{"name": "alsa_output.speakers", "label": "Speakers"}]
    assert pulse.app_streams() == [{"index": 61, "pid": 1234, "app": "firefox"}]
    assert pulse.find("Monitor of Speakers") == "alsa_output.speakers.monitor"


def test_pw_record_reads_a_mic_an_output_or_one_app(monkeypatch):
    _pipewire(monkeypatch)
    base = ["pw-record", "--raw", "--format=f32", "--rate=48000", "--channels=2"]
    mic = pulse.record_args("mic")
    assert mic[:5] == base and "--target" not in mic and mic[-1] == "-"
    desktop = pulse.record_args("desktop", pulse.DEFAULT_OUTPUT)
    assert "stream.capture.sink=true" in desktop and "--target" not in desktop
    speakers = pulse.record_args("desktop", "alsa_output.speakers.monitor")
    assert speakers[speakers.index("--target") + 1] == "alsa_output.speakers" and "stream.capture.sink=true" in speakers
    app = pulse.record_args("app", stream=61)
    assert app[app.index("--target") + 1] == "61"
    assert pulse.play_args("alsa_output.speakers", 48000)[-3:] == ["--target", "alsa_output.speakers", "-"]


def test_no_sound_tools_says_what_to_install(monkeypatch):
    monkeypatch.setattr(pulse.shutil, "which", lambda tool: None)
    assert pulse.tools() == "" and not pulse.available()
    assert "pipewire-bin" in pulse.NEEDS and "pulseaudio-utils" in pulse.NEEDS


def test_an_older_pw_record_without_raw_reads_through_a_wav_header(monkeypatch):
    """Build 30, Dew's Ubuntu 24.04.5: pw-record 1.0.5 said "unrecognized option '--raw'". Without it, it writes
    a WAV header first: SprigCast skips it, and gives pw-play one of its own."""
    import numpy as np

    monkeypatch.setattr(pulse, "_raw", [])
    monkeypatch.setattr(pulse.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(
        a, 0, b"  -h, --help  Show this help\n  -r, --remote  Remote daemon name\n", b""))
    assert not pulse.pw_raw()
    assert "--raw" not in pulse.record_args("mic") and "--raw" not in pulse.play_args(None, 48000)
    sound = np.arange(8, dtype=np.float32).tobytes()
    header = pulse.wav_header(48000)
    assert header[:4] == b"RIFF" and header[8:12] == b"WAVE" and len(header) == 44
    assert pulse.skip_wav_header(header[:20]) is None  # not all there yet
    assert pulse.skip_wav_header(header + sound) == sound
    assert pulse.skip_wav_header(sound) == sound  # no header: as it comes


def test_the_log_names_what_went_wrong_not_the_end_of_the_usage_text():
    usage = ("pw-record: unrecognized option '--raw'\npw-record [options] [<file>|-]\n"
             "  -q  --quality  Resampler quality (0 - 15) (default 4)\n")
    assert pulse.said_why(usage) == "pw-record: unrecognized option '--raw'"
    assert pulse.said_why("") == ""


def test_path_is_looked_through_once_for_many_questions(monkeypatch):
    """The mixer asks for every desktop sound at every step: looking through PATH each time was a seventh of its thread's
    Python (a garden like the user's Main, 2027-01-01)."""
    asked = []
    monkeypatch.setattr(pulse.shutil, "which", lambda tool: asked.append(tool) or f"/usr/bin/{tool}")
    now = [100.0]
    monkeypatch.setattr(pulse.time, "monotonic", lambda: now[0])
    assert [pulse.tools() for _ in range(50)] == ["pulse"] * 50 and asked == ["pactl", "parec"]
    now[0] += pulse.TOOLS_TTL_S + 0.1  # installed or removed meanwhile: seen after a moment
    monkeypatch.setattr(pulse.shutil, "which", lambda tool: None)
    assert pulse.tools() == ""
