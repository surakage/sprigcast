"""Display Capture and Window Capture on Linux (X11), through FFmpeg's x11grab (user 2026-11-29: Mac and Linux
get every leaf Windows has). Wayland lets no app see the screen this way, so there they aren't offered."""

import shutil
import subprocess
import sys
import time

import numpy as np
import pytest

from sprigcast.sources import x11_enum

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="X11 is Linux's")


@pytest.fixture
def xserver(monkeypatch):
    if not shutil.which("Xvfb"):
        pytest.skip("no Xvfb here")
    # Xvfb picks a free display itself and writes its number once it takes connections (-displayfd): a fixed
    # ":96" and a 0.8 s wait gave "connection reset" on the CI runner when the server wasn't ready yet
    # -noreset: else it starts over each time its last client leaves (list_monitors does), and whoever connects just
    # then is cut off: about 3 in 10 on a busy machine
    import os

    read, write = os.pipe()
    proc = subprocess.Popen(["Xvfb", "-displayfd", str(write), "-screen", "0", "1280x720x24", "-nolisten", "tcp",
                             "-noreset"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, pass_fds=(write,))
    os.close(write)
    number = b""
    started = time.monotonic()
    while not number.endswith(b"\n") and time.monotonic() - started < 20:
        part = os.read(read, 16)
        if not part:
            break
        number += part
    os.close(read)
    if not number.strip():
        proc.kill()
        pytest.fail("Xvfb didn't start")
    display = ":" + number.decode().strip()
    monkeypatch.setenv("DISPLAY", display)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    monkeypatch.setattr(x11_enum, "here", lambda: True)
    yield display
    proc.terminate()
    proc.wait(5)


def _green_window(title="Green window"):
    """A window as an app's, listed as a window manager would (Xvfb has none)."""
    from Xlib import X, display

    d = display.Display()
    screen = d.screen()
    window = screen.root.create_window(100, 50, 320, 200, 0, screen.root_depth, X.InputOutput, X.CopyFromParent,
                                       background_pixel=0x00FF00)
    window.set_wm_name(title)
    window.change_property(d.intern_atom("_NET_WM_PID"), d.intern_atom("CARDINAL"), 32, [99999])
    window.map()
    screen.root.change_property(d.intern_atom("_NET_CLIENT_LIST"), d.intern_atom("WINDOW"), 32, [window.id])
    d.sync()
    return d, window


def test_not_offered_on_wayland():
    assert not x11_enum.supported({"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0"})
    assert not x11_enum.supported({"XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"})
    assert x11_enum.supported({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"})
    assert not x11_enum.supported({})


def test_the_screen_and_a_window_are_listed(xserver):
    from sprigcast.sources import win32_enum

    monitors = win32_enum.list_monitors()
    assert [(m.index, m.width, m.height, m.primary, m.x, m.y) for m in monitors] == [(1, 1280, 720, True, 0, 0)]
    d, window = _green_window()
    try:
        found = win32_enum.list_windows()
        assert [(w.hwnd, w.title, w.pid) for w in found] == [(window.id, "Green window", 99999)]
        assert win32_enum.find_window("Green window").hwnd == window.id
        assert x11_enum.window_alive(window.id)
    finally:
        d.close()


def test_display_and_window_capture_show_what_x11_draws(xserver):
    from sprigcast.sources.capture import DisplayCaptureSource, WindowCaptureSource

    d, window = _green_window()
    screen = DisplayCaptureSource("d1", {"monitor": 1})
    one = WindowCaptureSource("w1", {"title": "Green window", "process": ""})
    try:
        screen.start()
        one.start()
        deadline = time.monotonic() + 10
        shot = picture = None
        while time.monotonic() < deadline and (shot is None or picture is None):
            time.sleep(0.1)
            shot = shot if shot is not None else screen.video_frame()
            picture = picture if picture is not None else one.video_frame()
        assert screen.channel_order == "BGRX" and shot.shape == (720, 1280, 4)
        assert list(shot[100, 150][:3]) == [0, 255, 0]  # the window, where it is on the screen
        assert picture.shape == (200, 320, 4) and list(picture[10, 10][:3]) == [0, 255, 0]
        assert screen.size == (1280, 720) and one.size == (320, 200)
        window.destroy()
        d.sync()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and one.status != "waiting for target":
            time.sleep(0.1)
        assert one.status == "waiting for target"  # closed: looked for again, as on Windows
    finally:
        screen.stop()
        one.stop()
        d.close()


def test_a_still_screen_isnt_drawn_again_and_a_change_is(xserver, monkeypatch, caplog):
    """x11grab hands over a still screen at the canvas's frame rate; each one was drawn again."""
    from sprigcast.sources import capture

    monkeypatch.setattr(capture.CaptureRate, "LOOK_S", 0.5)
    d, window = _green_window()
    screen = capture.DisplayCaptureSource("d1", {"monitor": 1, "cursor": False})

    def pictures(seconds):
        got, end = [], time.monotonic() + seconds
        while time.monotonic() < end:
            time.sleep(0.01)
            frame = screen.video_frame()
            if frame is not None:
                got.append(frame[100, 150].tolist())
        return got

    try:
        with caplog.at_level("INFO"):
            screen.start()
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not pictures(0.05):
                pass
            assert len(pictures(1.5)) <= 1  # about 90 came; only the one every two seconds may show
        window.unmap()
        d.sync()
        assert pictures(1.0)[-1][:3] != [0, 255, 0]
        assert "same as the one before and weren't drawn again" in caplog.text
    finally:
        screen.stop()
        d.close()


def test_padded_rows_are_cut_to_the_picture():
    class Plane(bytes):
        line_size = 16

    class Frame:
        width, height = 3, 2
        planes = [Plane(bytes(range(32)))]

    from sprigcast.sources.capture import bgrx_picture

    picture = bgrx_picture(Frame())
    assert picture.shape == (2, 3, 4) and picture[1, 0, 0] == 16 and np.array_equal(picture[0, 2], [8, 9, 10, 11])
