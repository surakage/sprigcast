"""SprigCast's own camera reader on Windows (native/core/src/camera_reader.cpp): the engine's player opens a real
DirectShow camera, SprigCast Camera (native/camera), with its own small graph instead of FFmpeg's input, and its
pictures reach the screen the same. CI registers the camera and sets SPRIGCAST_DSHOW_CAMERA=1 (core.yml); elsewhere
these skip. native/camera/tools/feed_test.py feeds the camera the way SprigCast does: a flat Y=180 NV12 picture."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_native_media import (
    player_lib,  # noqa: F401 (builds or finds the engine's media library)
)

from sprigcast import sprigcore

ROOT = Path(__file__).resolve().parents[1]
CAMERA = "video=SprigCast Camera"

pytestmark = pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("SPRIGCAST_DSHOW_CAMERA"),
                                reason="needs SprigCast Camera registered as a DirectShow camera (CI)")


def _wait(check, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return check()


@pytest.fixture
def devices(player_lib):  # noqa: F811
    if not sprigcore.camera_ready():
        pytest.skip("FFmpeg's input devices (libavdevice) aren't here")
    return True


@pytest.fixture
def fed():
    """SprigCast's side of SprigCast Camera, feeding it while a test reads it."""
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    feeder = subprocess.Popen([sys.executable, str(ROOT / "native/camera/tools/feed_test.py"), "40"], env=env)
    yield feeder
    feeder.kill()
    feeder.wait()


def _reader_env(value: str) -> None:
    """SPRIGCAST_CAMERA_READER as the engine reads it (the process's own environment, not Python's copy)."""
    ctypes.windll.kernel32.SetEnvironmentVariableW("SPRIGCAST_CAMERA_READER", value or None)


def _open(options: dict, fps=30):
    player = sprigcore.MediaPlayer(playing=True)
    player.set_picture("", (0, 0))
    player.set_device("dshow", [(CAMERA, options)], fps)
    return player


def _bright_picture(player):
    """The newest picture once SprigCast's own frame (Y=180) shows, not the camera's placeholder."""
    seen = []

    def lit():
        got = player.video_frame()
        if got is None or got == "blank":
            return False
        pixels, order = got
        seen.append(order)
        h = player.info().height
        return order.startswith("I420/") and abs(int(pixels[h // 2, pixels.shape[1] // 2]) - 180) <= 4

    assert _wait(lit, 20), f"SprigCast's frame never showed (orders seen: {seen[-3:]}, info: {player.info().status})"


def _faults_per_second(seconds=8.0) -> float:
    import psutil

    me = psutil.Process()
    start, then = me.memory_info().num_page_faults, time.monotonic()
    time.sleep(seconds)
    return (me.memory_info().num_page_faults - start) / (time.monotonic() - then)


@pytest.mark.parametrize("fmt", ["nv12", "yuyv422", "yuv420p"])
def test_the_own_reader_opens_a_directshow_camera_and_shows_its_pictures(devices, fed, fmt):
    _reader_env("")
    player = _open({"video_size": "1280x720", "framerate": "30", "pixel_format": fmt})
    try:
        assert _wait(lambda: player.info().status == b"ok" and player.info().width > 0, 20), player.info().status
        info = player.info()
        assert info.reader == 2, "SprigCast's own reader should have opened it, not FFmpeg's input"
        assert (info.given_width, info.given_height) == (1280, 720)
        _bright_picture(player)
        decoded = player.info().decoded
        time.sleep(1.0)
        assert player.info().decoded - decoded >= 10  # it keeps reading
    finally:
        player.close()


def test_ffmpeg_still_reads_it_when_asked_and_takes_more_page_faults(devices, fed):
    """SPRIGCAST_CAMERA_READER=ffmpeg is the old way, for comparing the two on one PC. The page faults a second of
    each are printed for the record (CI's machine is shared, so they aren't held to a number)."""
    options = {"video_size": "1920x1080", "framerate": "30", "pixel_format": "nv12"}
    rates = {}
    for which in ("own", "ffmpeg"):
        _reader_env("ffmpeg" if which == "ffmpeg" else "")
        player = _open(options)
        try:
            assert _wait(lambda: player.info().status == b"ok" and player.info().width > 0, 20), player.info().status
            assert player.info().reader == (1 if which == "ffmpeg" else 2)
            _bright_picture(player)
            rates[which] = _faults_per_second()
        finally:
            player.close()
            _reader_env("")
    print(f"page faults a second at 1080p30 NV12: own reader {rates['own']:,.0f}, FFmpeg's input {rates['ffmpeg']:,.0f}")
    sprigcore.drain_log()


def test_a_camera_that_isnt_there_is_left_to_ffmpeg_which_keeps_trying(devices):
    _reader_env("")
    player = sprigcore.MediaPlayer(playing=True)
    player.set_device("dshow", [("video=No Such Camera Here", {"video_size": "640x360", "pixel_format": "nv12"})], 30)
    try:
        assert _wait(lambda: player.info().status.startswith(b"camera not available"), 20)
        assert player.info().thread  # still trying, every 2 s
    finally:
        player.close()
