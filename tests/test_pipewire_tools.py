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
