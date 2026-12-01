"""Camera move on a Mac (user 2026-12-01: judge a Mac by what can be plugged into it): a USB webcam's own pan, tilt
and zoom through SprigCastCameraMove (packaging/unix/mac_camera_move.m), here a stand-in that speaks its lines."""

from __future__ import annotations

import sys
import textwrap

import pytest

from sprigcast.core import systems as _systems
from sprigcast.sources import camera_control as cc

REAL_HAS = _systems.has  # taken when the file loads: conftest offers everything during each test

FAKE = textwrap.dedent('''
    import sys
    name = sys.argv[1]
    if name != "Logi PTZ":
        print("none not a USB camera", flush=True)
        sys.exit(0)
    values = {"pan": 0, "zoom": 100}
    print("range pan -36000 36000 3600 0", flush=True)
    print("range zoom 100 500 1 100", flush=True)
    print("ready", flush=True)
    for line in sys.stdin:
        parts = line.split()
        if parts[0] == "get" and parts[1] in values:
            print(f"value {values[parts[1]]}", flush=True)
        elif parts[0] == "set" and parts[1] in values:
            values[parts[1]] = int(parts[2])
            print("ok", flush=True)
        else:
            print("error", flush=True)
''')


@pytest.fixture
def helper(tmp_path, monkeypatch):
    script = tmp_path / "fake_move.py"
    script.write_text(FAKE)
    runner = tmp_path / "SprigCastCameraMove"
    runner.write_text(f"#!/bin/sh\nexec {sys.executable} {script} \"$@\"\n")
    runner.chmod(0o755)
    monkeypatch.setenv(cc.MAC_ENV, str(runner))
    return runner


def test_a_usb_webcam_turns_through_the_helper(helper):
    camera = cc.open_mac_camera("Logi PTZ")
    assert camera is not None
    try:
        assert camera.range(cc.PAN) == (-36000, 36000, 3600, 0)
        assert camera.range(cc.ZOOM) == (100, 500, 1, 100)
        assert camera.range(cc.TILT) is None  # this camera doesn't tilt
        assert camera.get(cc.ZOOM) == 100
        assert camera.set(cc.ZOOM, 250)
        assert camera.get(cc.ZOOM) == 250
        assert camera.set(cc.PAN, -7200)
        assert camera.get(cc.PAN) == -7200
        assert not camera.set(cc.TILT, 10)
        assert camera.get(cc.TILT) is None
    finally:
        camera.close()
    assert camera.get(cc.ZOOM) is None  # closed: nothing is asked


def test_a_camera_that_cant_turn_gives_none(helper):
    assert cc.open_mac_camera("FaceTime HD Camera") is None


def test_no_helper_no_camera_move(monkeypatch, tmp_path):
    monkeypatch.setenv(cc.MAC_ENV, str(tmp_path / "missing"))
    assert cc.mac_helper_path() is None
    assert cc.open_mac_camera("Logi PTZ") is None


def test_open_camera_goes_to_the_helper_on_a_mac(helper, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    camera = cc.open_camera("Logi PTZ", "", None)
    try:
        assert isinstance(camera, cc.MacCameraControl)
    finally:
        camera.close()


def test_macs_offer_camera_move_when_the_helper_is_in_the_app(helper, monkeypatch, tmp_path):
    monkeypatch.setattr(_systems, "has", REAL_HAS)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert _systems.has("camera_controls")
    monkeypatch.setenv(cc.MAC_ENV, str(tmp_path / "missing"))
    assert not _systems.has("camera_controls")


def test_the_helper_is_built_into_the_mac_app():
    from pathlib import Path

    build = (Path(__file__).resolve().parents[1] / "packaging" / "build_unix.sh").read_text()
    assert '"$app/Contents/MacOS/SprigCastCameraMove" "$here/unix/mac_camera_move.m"' in build
