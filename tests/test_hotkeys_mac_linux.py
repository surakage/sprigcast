"""Global hotkeys on a Mac (Carbon's RegisterEventHotKey) and Linux (X11 key grabs), as on Windows (user
2026-11-29: Mac and Linux get what Windows has)."""

import shutil
import subprocess
import sys
import time

import pytest

from sprigcast.app import hotkeys, hotkeys_mac, hotkeys_x11


def test_combos_become_x11_and_mac_keys():
    assert hotkeys_x11.split("Ctrl+Alt+F5") == (["ctrl", "alt"], "F5")
    assert hotkeys_x11.split("Ctrl++") == (["ctrl"], "+")
    assert hotkeys_x11.split("Ctrl+Shift") is None  # modifiers alone aren't a hotkey
    assert [hotkeys_x11.keysym_name(k) for k in ("F5", "PgUp", "A", "-", "Space")] == [
        "F5", "Prior", "a", "minus", "space"]
    # On a Mac Qt's "Ctrl" is Command and "Meta" is Control.
    assert hotkeys_mac.combo_code("Ctrl+Shift+1") == (0x12, hotkeys_mac.CMD | hotkeys_mac.SHIFT)
    assert hotkeys_mac.combo_code("Meta+Alt+F5") == (0x60, hotkeys_mac.CONTROL | hotkeys_mac.OPTION)
    assert hotkeys_mac.combo_code("Ctrl+Shift") is None


def test_wayland_leaves_hotkeys_to_the_window():
    assert hotkeys_x11.supported({"DISPLAY": ":0"})
    assert not hotkeys_x11.supported({"DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"})
    assert not hotkeys_x11.supported({"DISPLAY": ":0", "XDG_SESSION_TYPE": "wayland"})
    assert not hotkeys_x11.supported({})


def test_each_system_names_its_own_taken_keys(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "Spotlight" in hotkeys.taken_by("Ctrl+Space") and hotkeys.taken_by("Meta+1") == ""
    monkeypatch.setattr(sys, "platform", "linux")
    assert "desktop" in hotkeys.taken_by("Alt+Tab") and "Windows" not in hotkeys.taken_by("Ctrl+C")
    monkeypatch.setattr(sys, "platform", "win32")
    assert "Windows" in hotkeys.taken_by("Meta+1")


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class FakeGrabber:
    made: list = []

    def __init__(self, bindings, takes=None):
        self.bindings = bindings
        self.grabbed = [c for c in bindings if takes is None or c in takes]
        self.stopped = False
        FakeGrabber.made.append(self)

    def stop(self):
        self.stopped = True


def test_a_mac_or_linux_hears_the_hotkeys_globally_and_leaves_the_rest_to_the_window(qapp, monkeypatch):
    from PySide6.QtWidgets import QWidget

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(hotkeys, "native_grabber", lambda b, names=None: FakeGrabber(b, takes={"F9"}))
    window = QWidget()
    keys = hotkeys.Hotkeys(window)
    fired = []
    keys.triggered.connect(fired.append)
    keys.apply({hotkeys.TOGGLE_STREAM: "F9", hotkeys.SCREENSHOT: "Ctrl+Alt+P"})
    grabber = FakeGrabber.made[-1]
    grabber.bindings["F9"][0]()
    assert fired == [hotkeys.TOGGLE_STREAM]
    assert keys.mode == "window" and len(keys._shortcuts) == 1  # the one another app had: while focused
    keys.stop()
    assert grabber.stopped


def test_push_to_talk_hears_press_and_let_go(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(hotkeys, "native_grabber", lambda b, names=None: FakeGrabber(b))
    changes = []
    push = hotkeys.PushKey(changes.append)
    push.apply("F13")
    down, up = FakeGrabber.made[-1].bindings["F13"]
    down(), down(), up()
    assert changes == [True, False] and push.mode == "global"
    down()
    push.stop()
    assert changes == [True, False, True, False]  # held as it stops counts as let go


@pytest.fixture
def xserver():
    if not shutil.which("Xvfb"):
        pytest.skip("no Xvfb here")
    display = ":97"
    proc = subprocess.Popen(["Xvfb", display, "-nolisten", "tcp", "-noreset"], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    time.sleep(0.8)
    yield display
    proc.terminate()
    proc.wait(5)


def test_an_x11_grab_hears_the_key_while_another_window_has_focus(xserver, monkeypatch):
    from Xlib import X, XK, display
    from Xlib.ext import xtest

    monkeypatch.setenv("DISPLAY", xserver)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    heard = []
    grabber = hotkeys_x11.Grabber({"Ctrl+F9": (lambda: heard.append("down"), lambda: heard.append("up"))})
    try:
        assert grabber.grabbed == ["Ctrl+F9"]
        other = display.Display(xserver)  # another app, typing
        ctrl = other.keysym_to_keycode(XK.string_to_keysym("Control_L"))
        f9 = other.keysym_to_keycode(XK.string_to_keysym("F9"))
        for kind, code in ((X.KeyPress, ctrl), (X.KeyPress, f9), (X.KeyRelease, ctrl), (X.KeyRelease, f9)):
            xtest.fake_input(other, kind, code)
            other.sync()
            time.sleep(0.05)
        deadline = time.monotonic() + 2
        while len(heard) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert heard == ["down", "up"]  # let go after Ctrl was: still heard
        other.close()
    finally:
        grabber.stop()


def test_a_key_another_app_grabbed_is_left_to_the_window(xserver, monkeypatch):
    from Xlib import X, XK, display

    monkeypatch.setenv("DISPLAY", xserver)
    other = display.Display(xserver)
    code = other.keysym_to_keycode(XK.string_to_keysym("F8"))
    other.screen().root.grab_key(code, X.ControlMask, True, X.GrabModeAsync, X.GrabModeAsync)
    other.sync()
    grabber = hotkeys_x11.Grabber({"Ctrl+F8": (lambda: None, None), "Ctrl+F7": (lambda: None, None)})
    try:
        assert grabber.grabbed == ["Ctrl+F7"]
    finally:
        grabber.stop()
        other.close()


@pytest.mark.skipif(sys.platform != "darwin", reason="Carbon is a Mac's")
def test_a_mac_registers_and_lets_go_of_its_hotkeys():
    grabber = hotkeys_mac.Grabber({"Ctrl+Alt+Shift+F19": (lambda: None, None)})
    assert grabber.grabbed == ["Ctrl+Alt+Shift+F19"]
    grabber.stop()

