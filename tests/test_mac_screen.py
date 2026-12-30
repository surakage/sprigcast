"""Display and Window Capture on a Mac (user 2026-12-01: build what Mac and Linux are missing). The helper is
ScreenCaptureKit, so it only runs on a Mac; a stand-in with the same lines and shared file checks SprigCast's side."""

from __future__ import annotations

import json
import sys
import textwrap
import time

import pytest

from sprigcast.sources import mac_screen

FAKE = textwrap.dedent('''
    import json, mmap, os, sys, tempfile, time
    args = sys.argv[1:]
    if args[0] == "list":
        windows = [{"id": 7, "title": "Notes", "app": "Notes", "bundle": "com.apple.Notes", "pid": 50,
                    "width": 800, "height": 600}]
        if "--own" in args:
            windows.append({"id": 9, "title": "SprigCast", "app": "SprigCast", "bundle": "", "pid": os.getppid(),
                            "width": 1200, "height": 800})
        print(json.dumps({"displays": [{"id": 2, "width": 1280, "height": 800, "x": 1440, "y": 0, "main": False},
                                       {"id": 1, "width": 2880, "height": 1800, "x": 0, "y": 0, "main": True}],
                          "windows": windows}))
        sys.exit(0)
    if "--window" in args and args[args.index("--window") + 1] == "404":
        print("not found", file=sys.stderr); sys.exit(2)
    if "--display" in args and args[args.index("--display") + 1] == "403":
        print("refused: declined", file=sys.stderr); sys.exit(3)
    w, h, stride = 6, 4, 32
    slot = stride * h
    fd, path = tempfile.mkstemp()
    os.ftruncate(fd, slot * 3)
    shared = mmap.mmap(fd, slot * 3)
    print(f"hello {os.getpid()} 2 1 /Applications/SprigCast.app/Contents/Helpers/SprigCastScreen.app", flush=True)
    print(f"shm {path} {slot} 3", flush=True)
    for n in range(3):
        for row in range(h):
            for col in range(w):
                shared[n * slot + row * stride + col * 4: n * slot + row * stride + col * 4 + 4] = bytes([n, row, col, 255])
        print(f"frame {n} {w} {h} {stride}", flush=True)
        time.sleep(0.05)
    if "--without" in args:
        print("without " + args[args.index("--without") + 1], flush=True)
    for line in sys.stdin:  # as the helper: it says which windows are out, never one it can't find (404)
        ids = [i for i in line.split(None, 1)[1].strip().split(",") if i and i != "404"] if " " in line.strip() else []
        print("without " + ",".join(ids), flush=True)
''')


@pytest.fixture
def fake(tmp_path, monkeypatch):
    if sys.platform == "win32":
        pytest.skip("the stand-in is a shell script")
    helper = tmp_path / "SprigCastScreen"
    helper.write_text(f"#!{sys.executable}\n" + FAKE)
    helper.chmod(0o755)
    monkeypatch.setenv(mac_screen.ENV, str(helper))
    mac_screen._listed.clear()
    return helper


def test_screens_and_windows_are_listed_main_screen_first(fake, monkeypatch):
    monitors = mac_screen.list_monitors()
    assert [(m.index, m.name, m.width, m.primary) for m in monitors] == [(1, "1", 2880, True), (2, "2", 1280, False)]
    assert mac_screen.display_id(2) == 2 and mac_screen.display_id(9) == 1  # a screen gone: the first one
    windows = mac_screen.list_windows()
    assert [(w.hwnd, w.title, w.process, w.app) for w in windows] == [(7, "Notes", "com.apple.Notes", "Notes")]
    assert len(mac_screen.list_windows(include_own=True)) == 2


def test_the_ui_thread_never_waits_on_a_held_listing(fake, monkeypatch):
    """Row 189: the Display capture card waited 0.5-1.1 s on the helper; a held listing comes back at once."""
    mac_screen.list_monitors()
    old = mac_screen._listed[False]
    mac_screen._listed[False] = (old[0] - 60, old[1])  # well past LIST_TTL_S
    ran = []
    monkeypatch.setattr(mac_screen.subprocess, "run", lambda *a, **k: ran.append(a) or pytest.fail("waited"))
    started = []
    monkeypatch.setattr(mac_screen, "_refresh_later", lambda own: started.append(own))
    assert [m.index for m in mac_screen.list_monitors()] == [1, 2]
    assert started == [False] and not ran


def test_warming_asks_nothing_before_the_mac_allows_recording(fake, monkeypatch):
    monkeypatch.setattr(mac_screen, "here", lambda: True)
    monkeypatch.setattr(mac_screen, "_allowed", lambda: False)
    started = []
    monkeypatch.setattr(mac_screen, "_refresh_later", lambda own: started.append(own))
    mac_screen.warm()
    assert started == []
    monkeypatch.setattr(mac_screen, "_allowed", lambda: True)
    mac_screen.warm()
    assert started == [False]


def test_pictures_come_through_the_shared_file(fake, caplog):
    caplog.set_level("INFO", logger=mac_screen.log.name)
    grab = mac_screen.Capture({"mac_display": 1}, fps=30, cursor=True)
    try:
        pictures = []
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and len(pictures) < 1:
            got = grab.take()
            if got is not None:
                pictures.append(got)
            time.sleep(0.01)
        time.sleep(0.3)
        newest = grab.take()
        assert pictures and pictures[0].shape == (4, 6, 4)
        assert newest is not None and newest[0, 0, 0] == 2  # the newest slot, not one behind
        assert newest[3, 5].tolist() == [2, 3, 5, 255]
        assert grab.take() is None  # nothing new since
        assert grab.size == (6, 4)
        # Row 196: who the helper is, so a report shows which process owns an extra Dock icon.
        assert "activation policy prohibited, LSUIElement yes, in SprigCastScreen.app" in caplog.text
    finally:
        grab.close()
    assert grab.exit_code() is not None  # it stops when its stdin closes


def test_a_refused_or_missing_target_says_why(fake):
    grab = mac_screen.Capture({"mac_display": 403}, fps=30, cursor=True)
    grab._thread.join(timeout=5)
    assert grab.proc.wait(timeout=5) == 3 and mac_screen.EXITS[3] == mac_screen.REFUSED
    grab.close()
    grab = mac_screen.Capture({"mac_window": 404}, fps=30, cursor=True)
    assert grab.proc.wait(timeout=5) == 2
    grab.close()


def test_display_and_window_capture_aim_at_the_mac_helper(fake, monkeypatch):
    from sprigcast.sources import capture, x11_enum

    monkeypatch.setattr(x11_enum, "here", lambda: False)
    monkeypatch.setattr(mac_screen, "here", lambda: True)
    monkeypatch.setattr(sys, "platform", "darwin")
    display = capture.DisplayCaptureSource("d", {"monitor": 2})
    assert display._target() == {"mac_display": 2}
    window = capture.WindowCaptureSource("w", {"title": "Notes", "process": "com.apple.Notes"})
    assert window._target() == {"mac_window": 7}
    from sprigcast.core import systems

    assert systems.has("screen_capture")


def test_the_listing_is_one_line_of_json(fake):
    import subprocess

    out = subprocess.run([str(fake), "list"], capture_output=True, check=True).stdout
    assert set(json.loads(out)) == {"displays", "windows"}


def test_the_helper_is_its_own_background_app_inside_sprigcast(tmp_path, monkeypatch):
    """Row 196: in Contents/MacOS the helper took SprigCast's Info.plist and a second SprigCast showed in the Dock
    while a Window capture leaf existed. It is its own LSUIElement app in Contents/Helpers now; an older app's
    Contents/MacOS copy is still found."""
    contents = tmp_path / "SprigCast.app" / "Contents"
    (contents / "Resources" / "python" / "bin").mkdir(parents=True)
    (contents / "MacOS").mkdir()
    (contents / "MacOS" / "SprigCastScreen").write_text("")
    monkeypatch.delenv(mac_screen.ENV, raising=False)
    monkeypatch.setattr(sys, "executable", str(contents / "Resources" / "python" / "bin" / "python3.12"))
    assert mac_screen.helper_path() == contents / "MacOS" / "SprigCastScreen"
    inner = contents / "Helpers" / "SprigCastScreen.app" / "Contents" / "MacOS"
    inner.mkdir(parents=True)
    (inner / "SprigCastScreen").write_text("")
    assert mac_screen.helper_path() == inner / "SprigCastScreen"


def test_the_helper_app_says_it_has_no_dock_icon():
    import plistlib
    from pathlib import Path

    plist = Path(__file__).resolve().parents[1] / "packaging" / "unix" / "mac_screen_Info.plist"
    info = plistlib.loads(plist.read_text().replace("@VERSION@", "0.5").encode())
    assert info["LSUIElement"] is True and info["CFBundleExecutable"] == "SprigCastScreen"
    build = (plist.parents[1] / "build_unix.sh").read_text()
    assert "Contents/Helpers/SprigCastScreen.app" in build and "mac_screen_Info.plist" in build


class _Engine:
    def __init__(self):
        self.said = []

    def shared_frame(self, source_id, slot, w, h, stride, slot_bytes):
        self.said.append((source_id, slot, w, h, stride, slot_bytes))


def test_with_the_native_engine_the_pictures_go_to_it_and_python_copies_none(fake, monkeypatch):
    """The engine maps the helper's file itself (Feed: "fd:<descriptor>:<inode>"); Python only says where each
    picture is. A Retina picture is 28 MB: Python copied one per frame before."""
    import os

    monkeypatch.setattr(mac_screen, "engine_feeds", lambda: True)
    grab = mac_screen.Capture({"mac_display": 1}, fps=30, cursor=True)
    engine = _Engine()
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not (grab.feed is not None and grab.feed.told):
            time.sleep(0.01)
        feed = grab.feed
        assert feed is not None and feed.startswith("fd:") and feed.holds
        fd, inode = (int(p) for p in feed[3:].split(":"))
        assert os.fstat(fd).st_ino == inode  # Python keeps the file open for the engine to map
        feed.link(engine, "screen")
        assert engine.said and engine.said[0][0] == "screen"  # the newest at once
        time.sleep(0.3)
        assert engine.said[-1][1:] == (2, 6, 4, 32, 32 * 4)  # the newest slot, its size, row length, slot size
        assert feed.state()[1:3] == (6, 4)
        picture = feed.read()  # a picture Python needs itself still gets the newest picture
        assert picture is not None and picture[3, 5].tolist() == [2, 3, 5, 255]
    finally:
        grab.close()
    assert grab.feed is None and not feed.linked
    with pytest.raises(OSError):
        os.fstat(fd)  # Python's copy closed with the capture


def test_without_the_native_engine_there_is_no_feed(fake, monkeypatch):
    monkeypatch.setattr(mac_screen, "engine_feeds", lambda: False)
    grab = mac_screen.Capture({"mac_display": 1}, fps=30, cursor=True)
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and grab.take() is None:
            time.sleep(0.01)
        assert grab.feed is None
    finally:
        grab.close()


def test_the_engine_feed_has_an_off_switch(monkeypatch):
    from sprigcast import sprigcore

    monkeypatch.setattr(mac_screen, "here", lambda: True)
    monkeypatch.setattr(sprigcore, "engine_choice", lambda: "native")
    monkeypatch.delenv("SPRIGCAST_NO_NATIVE_SCREEN", raising=False)
    assert mac_screen.engine_feeds()
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_SCREEN", "1")
    assert not mac_screen.engine_feeds()
    monkeypatch.delenv("SPRIGCAST_NO_NATIVE_SCREEN")
    monkeypatch.setattr(sprigcore, "engine_choice", lambda: "python")
    assert not mac_screen.engine_feeds()


def _soon(check, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not check():
        time.sleep(0.01)
    return check()


def test_windows_are_left_out_of_running_and_later_display_captures(fake):
    """Record My Screen's bar floats over the screen on a Mac only while it's really out of the picture."""
    grab = mac_screen.Capture({"mac_display": 1}, fps=30, cursor=True)
    later = window = None
    try:
        assert not mac_screen.left_out(31)
        mac_screen.leave_out([31])
        assert _soon(lambda: mac_screen.left_out(31)) and grab.without == {31}
        later = mac_screen.Capture({"mac_display": 2}, fps=30, cursor=True)
        window = mac_screen.Capture({"mac_window": 7}, fps=30, cursor=True)  # one window's picture has no others in it
        assert "--without" in later.proc.args and "--without" not in window.proc.args
        assert _soon(lambda: mac_screen.left_out(31))
        mac_screen.leave_out([404])  # macOS doesn't list it: never said to be out
        assert _soon(lambda: not grab.without) and not mac_screen.left_out(404)
        mac_screen.leave_out(())
        assert not mac_screen.left_out(31)
    finally:
        mac_screen.leave_out(())
        for capture in (grab, later, window):
            if capture is not None:
                capture.close()
    assert not list(mac_screen._running)


def test_a_window_number_is_only_read_on_a_mac(monkeypatch):
    monkeypatch.setattr(mac_screen, "here", lambda: False)
    assert mac_screen.window_id(object()) is None
