"""A Mac's desktop sound through SprigCast's Core Audio tap helper (sources/mac_desktop_sound.py): the helper's
float stereo comes into the source's buffer at 48 kHz, SprigCast's own pid is left out, and its problems are
passed on once."""

import os
import stat
import sys
import time

import numpy as np
import pytest

from sprigcast.core import systems
from sprigcast.sources import audio, mac_desktop_sound

FAKE = '''#!{python}
import struct, sys
args = sys.argv[1:]
open({seen!r}, "w").write(" ".join(args))
code = {code}
if code:
    sys.stderr.write("error: desktop sound needs macOS 14.2 or newer\\n"); sys.exit(code)
sys.stderr.write("format 44100 2\\n"); sys.stderr.flush()
sys.stdout.buffer.write(struct.pack("<8820f", *([0.5, -0.5] * 4410))); sys.stdout.flush()
sys.stdin.read()  # until SprigCast closes it
'''


def _helper(tmp_path, monkeypatch, code=0):
    path = tmp_path / "SprigCastDesktopAudio"
    seen = tmp_path / "args.txt"
    path.write_text(FAKE.format(python=sys.executable, seen=str(seen), code=code))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv(mac_desktop_sound.ENV, str(path))
    return seen


def _wait(check, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not check():
        time.sleep(0.05)
    return check()


def test_the_format_line():
    assert mac_desktop_sound.parse_format("format 48000 2") == 48000
    assert mac_desktop_sound.parse_format("format 44100.0 2") == 44100
    assert mac_desktop_sound.parse_format("error: no process tap (-1)") is None


def test_the_helper_is_found_inside_the_app(tmp_path, monkeypatch):
    contents = tmp_path / "SprigCast.app" / "Contents"
    (contents / "Resources" / "python" / "bin").mkdir(parents=True)
    (contents / "MacOS").mkdir()
    (contents / "MacOS" / "SprigCastDesktopAudio").write_text("")
    monkeypatch.delenv(mac_desktop_sound.ENV, raising=False)
    monkeypatch.setattr(mac_desktop_sound, "_FOUND", [])  # kept once found: this test's own list
    monkeypatch.setattr(sys, "executable", str(contents / "Resources" / "python" / "bin" / "python3.12"))
    assert mac_desktop_sound.helper_path() == contents / "MacOS" / "SprigCastDesktopAudio"
    monkeypatch.setattr(sys, "executable", "/nowhere/bin/python3.12")
    assert mac_desktop_sound.helper_path() == contents / "MacOS" / "SprigCastDesktopAudio"  # not looked up again


def test_the_default_leaves_sprigcast_out_on_a_mac(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert audio.leaves_out_sprigcast({"device": "default"})
    assert not audio.leaves_out_sprigcast({"device": "BlackHole 2ch"})  # a loopback driver, read like a mic
    assert "desktop sound" not in systems.start_line().lower()


def test_the_mac_sound_fills_the_buffer_at_48khz(tmp_path, monkeypatch):
    seen = _helper(tmp_path, monkeypatch)
    monkeypatch.setattr(mac_desktop_sound, "left_out", lambda *_source: [os.getpid()])
    monkeypatch.setattr(sys, "platform", "darwin")
    source = audio.DesktopAudioSource("desk", {"device": "default"})
    source.start()
    try:
        assert _wait(lambda: len(source.ring) >= 4000), source.status
        assert source.status == "capturing everything but SprigCast"
        block = source.read_block(2000)
        assert block.shape == (2000, 2)
        assert np.allclose(block[200:1800, 0], 0.5, atol=0.02) and np.allclose(block[200:1800, 1], -0.5, atol=0.02)
        assert seen.read_text() == f"--exclude-pid {os.getpid()}"
    finally:
        source.stop()
    assert source._thread is not None and not source._thread.is_alive()


def test_an_old_mac_is_told_once(tmp_path, monkeypatch, caplog):
    _helper(tmp_path, monkeypatch, code=2)
    monkeypatch.setattr(sys, "platform", "darwin")
    source = audio.DesktopAudioSource("desk", {"device": "default"})
    with caplog.at_level("INFO"):
        source.start()
        assert _wait(lambda: not source._thread.is_alive())
    source.stop()
    assert source.status == "desktop sound needs macOS 14.2 or newer"
    assert sum("14.2" in r.getMessage() for r in caplog.records) >= 1


def test_a_missing_helper_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv(mac_desktop_sound.ENV, str(tmp_path / "nothing"))
    monkeypatch.setattr(sys, "platform", "darwin")
    source = audio.DesktopAudioSource("desk", {"device": "default"})
    source.start()
    try:
        assert _wait(lambda: "missing" in source.status)
    finally:
        source.stop()


def test_one_apps_sound_on_a_mac(tmp_path, monkeypatch):
    """Application Audio on a Mac: the helper taps only that app's processes (--include-pid)."""
    import pytest

    seen = _helper(tmp_path, monkeypatch)
    capture = mac_desktop_sound.AppCapture({500, 501}, "Spotify", "music")
    try:
        assert _wait(lambda: len(capture.ring) >= 4000)
        assert capture.alive
        assert seen.read_text() == "--include-pid 500 --include-pid 501"
    finally:
        capture.close()
    assert not capture.alive
    _helper(tmp_path, monkeypatch, code=8)
    with pytest.raises(RuntimeError):
        mac_desktop_sound.AppCapture({500}, "Spotify", "music")


def test_sprigcast_and_every_program_it_started_are_left_out(monkeypatch):
    """The Mac echoed SprigCast's own listening (Maple, 0.6 build 5): its children are left out too."""
    from sprigcast.core import processes

    own = os.getpid()
    running = [processes.Running(own, 1, "python", 0), processes.Running(700, own, "QtWebEngineProcess", 0),
               processes.Running(701, 700, "helper", 0), processes.Running(800, 1, "Music", 0)]
    monkeypatch.setattr(processes, "snapshot", lambda: running)
    assert mac_desktop_sound.left_out() == sorted([own, 700, 701])
    # The helper itself is never one (Maple, build 9: each new helper restarted the next, every 20 s)
    running.append(processes.Running(900, own, f"/Applications/SprigCast.app/Contents/MacOS/{mac_desktop_sound.HELPER}", 0))
    assert mac_desktop_sound.left_out() == sorted([own, 700, 701])

    def broken():
        raise OSError("no ps")

    monkeypatch.setattr(processes, "snapshot", broken)
    assert mac_desktop_sound.left_out() == [own]


AGAIN_FAKE = '''#!{python}
import os, struct, sys
args = sys.argv[1:]
open({seen!r}, "a").write(" ".join(args) + "\\n")
sys.stderr.write("format 48000 2\\n"); sys.stderr.flush()
sys.stdout.buffer.write(struct.pack("<9600f", *([0.25] * 9600))); sys.stdout.flush()
if not os.path.exists({flag!r}):
    open({flag!r}, "w").write("1")
    sys.stderr.write("again: a process left out started playing sound\\n"); sys.stderr.flush()
    sys.exit(9)
sys.stdin.read()
'''


def test_the_helper_starts_again_at_once_when_sprigcast_begins_to_play(tmp_path, monkeypatch):
    path, seen, flag = tmp_path / "SprigCastDesktopAudio", tmp_path / "args.txt", tmp_path / "flag"
    path.write_text(AGAIN_FAKE.format(python=sys.executable, seen=str(seen), flag=str(flag)))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv(mac_desktop_sound.ENV, str(path))
    monkeypatch.setattr(mac_desktop_sound, "left_out", lambda *_source: [os.getpid()])
    monkeypatch.setattr(sys, "platform", "darwin")
    source = audio.DesktopAudioSource("desk", {"device": "default"})
    started = time.monotonic()
    source.start()
    try:
        assert _wait(lambda: seen.exists() and len(seen.read_text().splitlines()) == 2, 5)
        assert time.monotonic() - started < audio.RETRY_SECONDS  # no retry wait
        assert _wait(lambda: source.status == "capturing everything but SprigCast")
    finally:
        source.stop()


def test_a_program_sprigcast_starts_later_is_left_out_too(tmp_path, monkeypatch):
    seen = _helper(tmp_path, monkeypatch)
    own = os.getpid()
    pids = [[own]]
    monkeypatch.setattr(mac_desktop_sound, "left_out", lambda *_source: pids[0])
    monkeypatch.setattr(mac_desktop_sound, "LOOK_S", 0.1)
    monkeypatch.setattr(sys, "platform", "darwin")
    source = audio.DesktopAudioSource("desk", {"device": "default"})
    source.start()
    try:
        assert _wait(lambda: seen.exists() and seen.read_text() == f"--exclude-pid {own}")
        pids[0] = sorted([own, 4242])  # SprigCast started a sound player that stays
        assert _wait(lambda: seen.read_text() == " ".join(f"--exclude-pid {p}" for p in sorted([own, 4242])), 5)
    finally:
        source.stop()


def test_the_engine_is_handed_the_helper_and_its_left_out_list(tmp_path, monkeypatch):
    """Engine list item 6: the engine runs the helper (capture.cpp "helper" device) and its sound goes straight into
    the mix. Asked every mix block, so programs SprigCast starts later are looked for on a thread of their own and
    join the list once seen twice (the engine then starts the helper again with them left out)."""
    from sprigcast.sprigcore import OTHERS

    _helper(tmp_path, monkeypatch)
    own = os.getpid()
    pids = [[own]]
    monkeypatch.setattr(mac_desktop_sound, "left_out", lambda *_source: pids[0])
    monkeypatch.setattr(mac_desktop_sound, "LOOK_S", 0.05)
    monkeypatch.setattr(sys, "platform", "darwin")
    source = audio.DesktopAudioSource("desk", {"device": "default"})
    assert source.engine_reads_here
    device, kind = source.native_capture()
    helper = os.environ[mac_desktop_sound.ENV]
    assert kind == OTHERS and device == f"helper\t{helper}\t--exclude-pid\t{own}"
    pids[0] = [own, 4242]
    assert _wait(lambda: "4242" in source.native_capture()[0], 3)
    assert source.native_capture()[0].endswith("\t".join(f"--exclude-pid\t{p}" for p in sorted([own, 4242])))
    pids[0] = [own, 5151]  # 4242 ended and a new one came: the ended one drops off the list
    assert _wait(lambda: "5151" in source.native_capture()[0], 3)
    assert "4242" not in source.native_capture()[0]
    monkeypatch.setenv(mac_desktop_sound.ENGINE_OFF, "1")
    with pytest.raises(RuntimeError):
        source.native_capture()  # Python runs the helper, as before
    assert not audio.DesktopAudioSource("desk", {"device": "BlackHole 2ch"}).engine_reads_here


def test_pythons_helper_closes_when_the_engine_takes_it(tmp_path, monkeypatch):
    seen = _helper(tmp_path, monkeypatch)
    monkeypatch.setattr(mac_desktop_sound, "left_out", lambda *_source: [os.getpid()])
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(audio, "ENGINE_FIRST_WAIT", 0.0, raising=False)
    source = audio.DesktopAudioSource("desk", {"device": "default"})
    source.start()
    try:
        assert _wait(lambda: len(source.ring) >= 4000), source.status
        source.engine_captures(True)
        assert _wait(lambda: not _helper_running(seen), 5)
        source.engine_captures(False)
        assert _wait(lambda: source.status == "capturing everything but SprigCast")
    finally:
        source.stop()


def _helper_running(seen) -> bool:
    import subprocess

    out = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
    return any("SprigCastDesktopAudio" in line and "python" in line for line in out.splitlines())


def test_apps_split_into_channels_are_left_out_of_desktop_sound_too(monkeypatch):
    """Audio Split: Spotify put in Music plays there only, not in desktop sound as well (user 2026-12-14)."""
    from types import SimpleNamespace

    from sprigcast.core import processes

    running = [processes.Running(800, 1, "/Applications/Spotify.app/Contents/MacOS/Spotify", 0),
               processes.Running(801, 800, "Spotify Helper", 0), processes.Running(900, 1, "Music", 0),
               processes.Running(950, 1, "Safari", 0), processes.Running(951, 950, "WebContent", 0)]
    source = SimpleNamespace(settings={"split_apps": ["spotify"], "split_pids": ["950"]})
    assert mac_desktop_sound.split_pids(source, running) == [800, 801, 950, 951]
    assert mac_desktop_sound.split_pids(SimpleNamespace(settings={}), running) == []
    monkeypatch.setattr(processes, "snapshot", lambda: running)
    assert set(mac_desktop_sound.left_out(source)) >= {800, 801, 950, 951}
    assert 900 not in mac_desktop_sound.left_out(source) and 800 not in mac_desktop_sound.left_out()


def test_page_renderers_that_play_no_sound_dont_join_the_list(monkeypatch):
    """Maple build 13: each new page renderer restarted the desktop sound tap (12 times in 37 min)."""
    from sprigcast.core import processes

    own = os.getpid()
    args = {700: ["--type=renderer"], 701: ["--type=utility", "--utility-sub-type=audio.mojom.AudioService"],
            702: ["--type=gpu-process"], 703: None}
    monkeypatch.setattr(mac_desktop_sound, "program_args", lambda pid: args[pid])
    mac_desktop_sound._silent.clear()
    running = [processes.Running(own, 1, "python", 0)] + [
        processes.Running(pid, own, "/x/QtWebEngineProcess", 0) for pid in args]
    monkeypatch.setattr(processes, "snapshot", lambda: running)
    assert mac_desktop_sound.left_out() == sorted([own, 701, 703])  # the audio service, and one that can't be read
    assert 703 not in mac_desktop_sound._silent  # read again next look, not kept as "plays sound"


def test_live_captions_helper_doesnt_join_the_list(monkeypatch):
    """Maple build 15: Live Captions' helper starting restarted the desktop sound tap twice per garden visit."""
    from sprigcast.core import processes

    own = os.getpid()
    running = [processes.Running(own, 1, "python", 0), processes.Running(800, own, "/x/captions/SprigCastCaptions", 0),
               processes.Running(801, own, "/x/afplay", 0)]
    monkeypatch.setattr(processes, "snapshot", lambda: running)
    assert mac_desktop_sound.left_out() == sorted([own, 801])  # a sound player still is


def test_a_page_part_read_on_the_next_look_doesnt_restart_the_tap(monkeypatch):
    """Maple build 14: a renderer whose command line wasn't readable yet counted as playing sound for good."""
    from sprigcast.core import processes

    own = os.getpid()
    args = {704: None}
    monkeypatch.setattr(mac_desktop_sound, "program_args", lambda pid: args[pid])
    mac_desktop_sound._silent.clear()
    running = [processes.Running(own, 1, "python", 0), processes.Running(704, own, "/x/QtWebEngineProcess", 0)]
    monkeypatch.setattr(processes, "snapshot", lambda: running)
    assert 704 in mac_desktop_sound.left_out()
    args[704] = ["--type=renderer"]  # readable a moment later
    assert 704 not in mac_desktop_sound.left_out()


def test_chromiums_sound_program_is_kept_for_the_session_on_a_mac():
    """Maple build 14: it started with each bloom of pages and ended a minute after, restarting the tap each time.
    SprigCastPages keeps it a day on macOS."""
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "native" / "pages" / "src" / "main.cpp").read_text(encoding="utf-8")
    mac = src[src.index("#if defined(__APPLE__)\n    // Chromium's audio service"):]
    mac = mac[: mac.index("#endif")]
    assert '"audio-service-quit-timeout-ms", "86400000"' in mac
