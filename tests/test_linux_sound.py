"""Linux sound and cameras (Mac/Linux parity with Windows, user 2026-11-29): mics, desktop sound and one app's
sound through PulseAudio or PipeWire's pactl and parec (sources/pulse.py), and V4L2 cameras."""

import json
import os
import stat
import sys
import time

import numpy as np
import pytest

from sprigcast.sources import app_audio, audio, camera, pulse

SOURCES = [
    {"name": "alsa_input.usb-Fifine.mono", "description": "Fifine Microphone", "monitor_of_sink": "n/a"},
    {"name": "alsa_output.pci.analog-stereo.monitor", "description": "Monitor of Built-in Audio",
     "monitor_of_sink": "alsa_output.pci.analog-stereo"},
]


def _tools(tmp_path, monkeypatch, sink_inputs=()):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "sources.json").write_text(json.dumps(SOURCES))
    (tmp_path / "sink-inputs.json").write_text(json.dumps(list(sink_inputs)))
    pactl = bin_dir / "pactl"
    pactl.write_text(f"#!/bin/sh\ncat {tmp_path}/$4.json\n")
    parec = bin_dir / "parec"
    parec.write_text(f"""#!{sys.executable}
import struct, sys, time
open({str(tmp_path / 'parec-args.txt')!r}, "a").write(" ".join(sys.argv[1:]) + "\\n")
for _ in range(200):
    sys.stdout.buffer.write(struct.pack("<960f", *([0.25, -0.25] * 480))); sys.stdout.flush(); time.sleep(0.01)
""")
    for tool in (pactl, parec):
        tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(sys, "platform", "linux")
    pulse._cached.clear()
    return tmp_path / "parec-args.txt"


def _wait(check, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not check():
        time.sleep(0.05)
    return check()


def test_linux_lists_mics_and_outputs(tmp_path, monkeypatch):
    _tools(tmp_path, monkeypatch)
    assert [d.name for d in audio.list_audio_devices(loopback=False)] == ["Fifine Microphone"]
    assert [d.name for d in audio.list_audio_devices(loopback=True)] == ["Monitor of Built-in Audio"]
    assert pulse.find("Fifine Microphone") == "alsa_input.usb-Fifine.mono"


def test_without_pulse_tools_nothing_is_listed(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "linux")
    assert audio.list_audio_devices(loopback=False) == []


@pytest.mark.parametrize("cls,device,target", [(audio.MicSource, "Fifine Microphone", "alsa_input.usb-Fifine.mono"),
                                               (audio.DesktopAudioSource, "default", pulse.DEFAULT_OUTPUT)])
def test_linux_sound_fills_the_buffer(tmp_path, monkeypatch, cls, device, target):
    args = _tools(tmp_path, monkeypatch)
    source = cls("s", {"device": device})
    assert not source.leaves_out_sprigcast if cls is audio.DesktopAudioSource else True
    source.start()
    try:
        assert _wait(lambda: len(source.ring) >= 2000), source.status
        assert source.status.startswith("capturing")
        block = source.read_block(1000)
        assert np.allclose(block[:, 0], 0.25) and np.allclose(block[:, 1], -0.25)
        assert f"-d {target}" in args.read_text()
    finally:
        source.stop()


def test_one_apps_sound_follows_its_streams(tmp_path, monkeypatch):
    me = os.getpid()
    args = _tools(tmp_path, monkeypatch, [
        {"index": 41, "properties": {"application.process.id": str(me + 1), "application.process.binary": "spotify"}},
        {"index": 42, "properties": {"application.process.id": "999999", "application.process.binary": "firefox"}},
    ])
    capture = pulse.AppCapture({me, me + 1}, "spotify", "music")
    try:
        assert capture.alive
        assert _wait(lambda: args.exists() and "--monitor-stream=41" in args.read_text())
        assert "--monitor-stream=41" in args.read_text() and "--monitor-stream=42" not in args.read_text()
    finally:
        capture.close()
    with pytest.raises(RuntimeError, match="no sound yet"):
        pulse.AppCapture({123456789}, "discord", "voice")


def test_app_names_match_on_every_system():
    assert app_audio.plain_app("Spotify.exe") == "spotify" == app_audio.plain_app("Spotify")
    music = app_audio.wanted_apps({"preset": "music"})
    assert "spotify" in music and "music" in music  # Apple Music is "Music" on a Mac
    processes = [(10, 1, "Google Chrome"), (11, 10, "Google Chrome Helper"), (20, 1, "spotify")]
    assert app_audio.root_processes(processes, app_audio.wanted_apps({"preset": "browser"})) == {10: "Google Chrome"}
    assert app_audio.tree(processes, 10) == {10, 11}


def test_linux_lists_v4l2_cameras(tmp_path):
    for number, name, index in ((0, "HD Pro Webcam C920", "0"), (1, "HD Pro Webcam C920", "1"),
                                (2, "Cam Link 4K", "0")):
        node = tmp_path / f"video{number}"
        node.mkdir()
        (node / "name").write_text(name + "\n")
        (node / "index").write_text(index + "\n")
    found = camera.v4l2_cameras(str(tmp_path))
    assert [(c.index, c.name, c.path) for c in found] == [(0, "HD Pro Webcam C920", "/dev/video0"),
                                                          (2, "Cam Link 4K", "/dev/video2")]


def test_the_process_list_reads_proc_like_psutil(tmp_path):
    """Row 184 (build 32): psutil's scan in five App sound rows held the window 9 s. /proc is read directly."""
    from sprigcast.sources.app_audio import _proc_processes

    for pid, stat, cmd in ((1, b"1 (systemd) S 0 1 1", b"/sbin/init\0"),
                           (42, b"42 (Web Content (x)) S 1 42 42", b""),
                           (77, b"77 (gnome-text-edit) S 42 77", b"/usr/bin/gnome-text-editor\0--new\0")):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "stat").write_bytes(stat)
        (tmp_path / str(pid) / "cmdline").write_bytes(cmd)
    (tmp_path / "self").mkdir()
    assert sorted(_proc_processes(str(tmp_path))) == [(1, 0, "systemd"), (42, 1, "Web Content (x)"),
                                                      (77, 42, "gnome-text-editor")]
