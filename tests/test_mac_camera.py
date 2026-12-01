"""SprigCast Camera on a Mac (user 2026-12-01: build what Mac and Linux are missing): a camera extension in the app,
fed by a small helper while an app watches."""

from __future__ import annotations

import plistlib
import queue
import re
import sys
from pathlib import Path

import pytest

from sprigcast.core import systems
from sprigcast.output import mac_camera, virtualcam

REAL_HAS = systems.has  # taken when the file loads: conftest offers everything during each test

ROOT = Path(__file__).resolve().parents[1]
UNIX = ROOT / "packaging" / "unix"


class FakeProc:
    """A feed helper: lines put on `out` come out of its stdout; what SprigCast writes lands in `sent`."""

    def __init__(self):
        self.out: queue.Queue = queue.Queue()
        self.sent: list[bytes] = []
        self.code = None
        proc = self

        class In:
            closed = False

            def write(self, data):
                if self.closed or proc.code is not None:
                    raise BrokenPipeError("gone")
                proc.sent.append(data)

            def flush(self):
                pass

            def close(self):
                self.closed = True
                proc.out.put(None)

        self.stdin = In()
        self.stdout = iter(self.out.get, None)

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        if self.code is None:
            self.code = 0
        return self.code

    def kill(self):
        self.code = -9


def wait_for(check, seconds=2.0):
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return check()


@pytest.fixture
def block(tmp_path):
    import mmap

    path = tmp_path / "frames"
    path.write_bytes(bytes(mac_camera.SLOT * mac_camera.SLOTS))
    with open(path, "r+b") as f:
        frames = mmap.mmap(f.fileno(), 0)
    proc = FakeProc()
    made = mac_camera.FeedBlock(proc, frames, str(path), clock=lambda: 5000)
    yield made, proc, frames
    made.close()


def test_frames_go_to_the_helper_only_while_an_app_watches(block):
    made, proc, frames = block
    assert made.valid and made.wanted() == mac_camera.CAMERA_SIZE
    assert made.heartbeat() == 0  # nobody watching: VirtualCamera taps nothing
    assert not made.write(4, 2, bytes(12))
    proc.out.put(b"ready\n")
    proc.out.put(b"watching 1\n")
    assert wait_for(lambda: made.watching)
    assert made.heartbeat() == 5000
    assert made.write(4, 2, bytes(range(12)))
    assert proc.sent == [b"frame 0 4 2\n"]
    assert frames[:12] == bytes(range(12))


def test_the_frames_file_name_goes_once_the_helper_has_it_mapped(block):
    made, proc, _frames = block
    assert Path(made.path).exists()
    proc.out.put(b"ready\n")
    assert wait_for(lambda: not Path(made.path).exists())


def test_a_slot_the_helper_hasnt_read_is_never_overwritten(block):
    made, proc, frames = block
    made.watching = True
    for n in range(mac_camera.SLOTS):
        assert made.write(4, 2, bytes([n + 1]) * 12)
    assert not made.write(4, 2, bytes(12))  # all three are waiting: this frame is skipped
    assert [line.split()[1] for line in proc.sent] == [b"0", b"1", b"2"]
    proc.out.put(b"done 1\n")
    assert wait_for(lambda: 1 not in made._busy)
    assert made.write(4, 2, bytes([9]) * 12)
    assert proc.sent[-1] == b"frame 1 4 2\n"
    assert frames[mac_camera.SLOT: mac_camera.SLOT + 12] == bytes([9]) * 12


def test_a_helper_that_stopped_is_no_longer_valid(block):
    made, proc, _frames = block
    made.watching = True
    proc.code = 2
    assert not made.valid and made.wanted() == (0, 0) and made.heartbeat() == 0
    assert not made.write(4, 2, bytes(12))


def test_a_frame_too_big_for_a_slot_is_refused(block):
    made, _proc, _frames = block
    made.watching = True
    assert not made.write(3840, 2160, bytes(3840 * 2160 * 3 // 2))


def test_the_helper_starts_with_a_frames_file_and_not_again_right_after(tmp_path, monkeypatch):
    helper = tmp_path / "SprigCastCameraFeed"
    helper.write_text("")
    monkeypatch.setenv(mac_camera.ENV, str(helper))
    monkeypatch.setattr(mac_camera, "_last_start", -100.0)
    started = []

    def popen(args, **kw):
        started.append(args)
        proc = FakeProc()
        proc.stdout = iter(())  # the reader ends at once
        return proc

    made = mac_camera.open_block(popen=popen, clock=lambda: 10.0)
    assert made is not None and started[0][0] == str(helper)
    frames = Path(started[0][1])
    assert frames.stat().st_size == mac_camera.SLOT * mac_camera.SLOTS
    assert mac_camera.open_block(popen=popen, clock=lambda: 11.0) is None  # within RESTART_S
    made.close()
    assert not frames.exists()


def test_installed_asks_the_helper_once_then_again_on_a_worker(tmp_path, monkeypatch):
    helper = tmp_path / "SprigCastCameraFeed"
    helper.write_text("")
    monkeypatch.setenv(mac_camera.ENV, str(helper))
    monkeypatch.setattr(mac_camera, "_checked", None)
    asked = []
    now = [0.0]

    class Done:
        def __init__(self, code):
            self.returncode = code

    def run(args, **kw):
        asked.append(args)
        return Done(0 if len(asked) > 1 else 1)

    assert mac_camera.installed(run=run, clock=lambda: now[0]) is False
    assert asked == [[str(helper), "--check"]]
    assert mac_camera.installed(run=run, clock=lambda: now[0]) is False  # kept
    assert len(asked) == 1
    now[0] = 5.0
    assert mac_camera.installed(run=run, clock=lambda: now[0]) is False  # the last answer, while a worker asks
    assert wait_for(lambda: mac_camera._checked[1] is True)
    assert mac_camera.installed(run=run, clock=lambda: now[0]) is True


def test_only_an_app_in_applications_counts(tmp_path):
    assert mac_camera.in_applications(Path("/Applications/SprigCast.app/Contents"))
    assert not mac_camera.in_applications(tmp_path / "SprigCast.app" / "Contents")


def test_the_camera_needs_the_app_in_applications(tmp_path, monkeypatch):
    monkeypatch.setattr(mac_camera, "bundled", lambda: True)
    monkeypatch.setattr(mac_camera, "in_applications", lambda base=None: False)
    assert mac_camera.supported() == (False, mac_camera.APPLICATIONS)
    monkeypatch.setattr(mac_camera, "in_applications", lambda base=None: True)
    assert mac_camera.supported() == (True, "")
    monkeypatch.setattr(mac_camera, "bundled", lambda: False)
    assert mac_camera.supported() == (False, mac_camera.MISSING)


def test_setup_runs_the_apps_own_program_and_opens_settings_when_macos_asks(tmp_path, monkeypatch):
    launcher = tmp_path / "SprigCast"
    launcher.write_text("")
    monkeypatch.setattr(mac_camera, "launcher_path", lambda: launcher)
    monkeypatch.setattr(mac_camera, "_checked", (0.0, False))
    ran, opened = [], []

    class Proc:
        stdout = iter(["approval\n", "done\n"])

        def wait(self):
            return 0

    def popen(args, **kw):
        ran.append(args)
        return Proc()

    assert mac_camera._ask("install", popen=popen, opener=lambda: opened.append(1))
    assert ran == [[str(launcher), "--camera", "install"]]
    assert wait_for(lambda: opened == [1] and mac_camera._checked is None)


def test_setup_without_the_launcher_says_it_didnt_start(monkeypatch):
    monkeypatch.setattr(mac_camera, "launcher_path", lambda: None)
    assert not mac_camera.set_up()


def test_virtualcam_uses_the_mac_camera_on_a_mac(monkeypatch):
    monkeypatch.setattr(virtualcam, "on_linux", lambda: False)
    monkeypatch.setattr(virtualcam, "on_mac", lambda: True)
    monkeypatch.setattr(mac_camera, "supported", lambda: (True, ""))
    monkeypatch.setattr(mac_camera, "installed", lambda: True)
    monkeypatch.setattr(mac_camera, "set_up", lambda: "set up")
    monkeypatch.setattr(mac_camera, "remove", lambda: "removed")
    monkeypatch.setattr(mac_camera, "open_block", lambda: "block")
    assert virtualcam.supported() == (True, "")
    assert virtualcam.installed() and virtualcam.set_up() == "set up" and virtualcam.remove() == "removed"
    assert virtualcam.open_block() == "block"
    cam = virtualcam.VirtualCamera(engine=None, canvases=lambda: [])
    assert cam.start() and cam.error == ""
    monkeypatch.setattr(mac_camera, "installed", lambda: False)
    assert not cam.start() and cam.error == "Set up the camera first."


def test_macs_list_the_camera_only_when_the_app_carries_it(monkeypatch):
    monkeypatch.setattr(systems, "has", REAL_HAS)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(mac_camera, "bundled", lambda: False)
    assert not systems.has("virtual_camera")
    monkeypatch.setattr(mac_camera, "bundled", lambda: True)
    assert systems.has("virtual_camera")


# Packaging -------------------------------------------------------------------------------------

def _plist(name: str, team: str = "ABCDE12345") -> dict:
    return plistlib.loads((UNIX / name).read_text().replace("@TEAM_ID@", team).encode())


def test_the_extensions_service_name_starts_with_one_of_its_app_groups():
    info = _plist("mac_camera_Info.plist")
    groups = _plist("camera_extension.entitlements")["com.apple.security.application-groups"]
    service = info["CMIOExtension"]["CMIOExtensionMachServiceName"]
    assert any(service.startswith(group + ".") or service.startswith(group) for group in groups)
    assert "ABCDE12345.com.slothbloom.sprigcast" in groups  # macOS 14 knows only team-prefixed groups
    assert info["CFBundlePackageType"] == "SYSX"
    assert info["CFBundleIdentifier"] == "com.slothbloom.sprigcast.camera"
    assert mac_camera.EXTENSION == info["CFBundleIdentifier"] + ".systemextension"
    assert _plist("camera_extension.entitlements")["com.apple.security.app-sandbox"] is True


def test_the_apps_camera_entitlements_keep_everything_it_has_without_them():
    plain = _plist("entitlements.plist")
    camera = _plist("entitlements_camera_install.plist")
    assert plain.items() <= camera.items()  # they replace the plain ones, never add to them
    assert camera["com.apple.developer.system-extension.install"] is True
    assert camera["com.apple.security.application-groups"] == \
        _plist("camera_extension.entitlements")["com.apple.security.application-groups"]


def test_the_extension_and_its_feed_helper_agree_on_the_camera():
    ext = (UNIX / "mac_camera_extension.m").read_text()
    feed = (UNIX / "mac_camera_feed.m").read_text()
    device = re.search(r'kDeviceID = @"([0-9A-F-]+)"', ext)[1]
    assert f'#define DEVICE_UID "{device}"' in feed
    assert re.search(r'kFeedName = @"([^"]+)"', ext)[1] == re.search(r'#define FEED_NAME "([^"]+)"', feed)[1]
    assert re.search(r'kName = @"([^"]+)"', ext)[1] == mac_camera.LABEL
    assert '"4cc_wtch_glob_0000"' in ext and "#define WATCHED_SELECTOR 'wtch'" in feed
    width, height = mac_camera.CAMERA_SIZE
    assert f"kWidth = {width}, kHeight = {height}" in ext
    assert f"#define MAX_W {width}" in feed and f"#define MAX_H {height}" in feed


def test_the_mac_build_compiles_the_camera_and_puts_it_in_only_with_the_profiles():
    script = (ROOT / "packaging" / "build_unix.sh").read_text()
    assert "mac_camera_extension.m" in script and "mac_camera_feed.m" in script
    assert "macos_camera_install.m" in script and "-DSPRIGCAST_CAMERA" in script
    assert 'Contents/Library/SystemExtensions/com.slothbloom.sprigcast.camera.systemextension' in script
    assert '"$MACOS_PROFILE_CAMERA_FILE" "$ext/Contents/embedded.provisionprofile"' in script
    launcher = (UNIX / "macos_launcher.c").read_text()
    assert 'strcmp(argv[1], "--camera")' in launcher


def test_macos_refusing_the_apps_location_says_to_move_it(tmp_path, monkeypatch):
    launcher = tmp_path / "SprigCast"
    launcher.write_text("")
    monkeypatch.setattr(mac_camera, "launcher_path", lambda: launcher)
    monkeypatch.setattr(mac_camera, "bundled", lambda: True)
    monkeypatch.setattr(mac_camera, "in_applications", lambda base=None: True)
    monkeypatch.setattr(mac_camera, "_refused_location", False)

    class Proc:
        stdout = iter(["failed 4\n"])

        def wait(self):
            return 1

    assert mac_camera._ask("install", popen=lambda args, **kw: Proc(), opener=lambda: None)
    assert wait_for(lambda: mac_camera.supported() == (False, mac_camera.APPLICATIONS))


def test_the_launcher_says_when_the_build_has_no_camera():
    installer = (UNIX / "macos_camera_install.m").read_text()
    assert 'say("missing")' in installer
    assert installer.index('say("missing")') < installer.index("submitRequest")
