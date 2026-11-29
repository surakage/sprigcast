"""Mac cameras and microphones through FFmpeg's AVFoundation input (sources/avfoundation.py). The user's MacBook Pro
listed no built-in camera and no mic on test build 25 (2026-11-29)."""

import sys

import numpy as np

from sprigcast.sources import avfoundation

LISTING = [
    "AVFoundation indev @ 0x7f9: AVFoundation video devices:",
    "AVFoundation indev @ 0x7f9: [0] FaceTime HD Camera",
    "AVFoundation indev @ 0x7f9: [1] Suraruisuh's iPhone Camera",
    "AVFoundation indev @ 0x7f9: [2] Capture screen 0",
    "AVFoundation indev @ 0x7f9: AVFoundation audio devices:",
    "AVFoundation indev @ 0x7f9: [0] MacBook Pro Microphone",
    "AVFoundation indev @ 0x7f9: [1] BlackHole 2ch",
    ": Input/output error",
]


def test_the_listing_gives_cameras_and_mics_without_screens():
    video, audio = avfoundation.parse_listing(LISTING)
    assert video == [(0, "FaceTime HD Camera"), (1, "Suraruisuh's iPhone Camera")]
    assert audio == [(0, "MacBook Pro Microphone"), (1, "BlackHole 2ch")]


def test_whole_frame_rates_are_asked_for():
    modes = avfoundation.camera_modes(1920, 1080, 60)
    assert modes[0] == {"video_size": "1920x1080", "framerate": "60", "pixel_format": "nv12"}
    assert {"video_size": "1920x1080", "framerate": "30", "pixel_format": "nv12"} in modes
    assert all("29.97" not in str(m) for m in modes)  # FFmpeg's default, which FaceTime cameras refuse
    assert modes[-1] == {"framerate": "30"}


def test_a_mac_lists_its_cameras_and_mics(monkeypatch):
    from sprigcast.sources import audio, camera

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(avfoundation, "list_devices", lambda fresh=False: avfoundation.parse_listing(LISTING))
    assert [c.name for c in camera.list_cameras()] == ["FaceTime HD Camera", "Suraruisuh's iPhone Camera"]
    assert [d.name for d in audio.list_audio_devices(loopback=False)] == ["MacBook Pro Microphone", "BlackHole 2ch"]
    assert audio.list_audio_devices(loopback=True) == []  # desktop sound comes later


def test_a_mac_mic_fills_the_buffer_at_48khz(monkeypatch):
    import av

    from sprigcast.sources import audio

    monkeypatch.setattr(sys, "platform", "darwin")
    frame = av.AudioFrame.from_ndarray(np.full((1, 4410), 0.25, dtype=np.float32), format="fltp", layout="mono")
    frame.sample_rate = 44100
    opened = []

    class Stream:
        pass

    class Container:
        streams = type("S", (), {"audio": [Stream()]})()

        def demux(self, stream):
            packet = type("P", (), {"decode": lambda self: [frame]})()
            for _ in range(10):
                yield packet
            src._stop.set()

        def close(self):
            pass

    monkeypatch.setattr(avfoundation, "open_microphone", lambda name: opened.append(name) or Container())
    src = audio.MicSource("mic", {"device": "default"})
    src._run()
    assert opened == ["default"]
    got = src.ring.read(len(src.ring))
    assert got.shape[1] == 2 and 40000 < len(got) <= audio.MAX_BUFFER + 1 or len(got) == audio.MAX_BUFFER
    assert abs(float(got[len(got) // 2, 0]) - 0.25) < 0.01


def test_a_mac_camera_opens_through_avfoundation(monkeypatch):
    from sprigcast.sources import camera

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(avfoundation, "available", lambda: True)
    asked = []
    monkeypatch.setattr(avfoundation, "open_camera",
                        lambda name, w, h, fps, errors=None: asked.append((name, w, h, fps)) or "container")
    feed = camera._Feed("cam", {"name": "FaceTime HD Camera", "width": 1280, "height": 720, "fps": 30})
    device = camera.CameraDevice(0, "FaceTime HD Camera", "")
    assert feed._open_ffmpeg(device) == "container"
    assert asked == [("FaceTime HD Camera", 1280, 720, 30)]
    monkeypatch.setattr(avfoundation, "open_camera", lambda *a, **k: None)
    assert feed._open_ffmpeg(device) is None and "Privacy & Security" in feed.status


def test_a_mac_finds_opengl_functions_by_name(monkeypatch):
    """No GetProcAddress on a Mac: OpenGL.framework hands out each function by name (report SC-E2SLME: none were
    found and every read-back held Python's lock)."""
    import ctypes.util

    from sprigcast.render import gl_unlocked

    find = gl_unlocked.mac_lookup(ctypes.util.find_library("c"))  # any library: looked up the same way
    assert find(b"strlen") and find(b"glNotThere") is None
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(gl_unlocked, "mac_lookup", lambda: find)
    assert gl_unlocked._resolvers() == [find]


def test_a_mac_lists_without_loading_opencv(monkeypatch):
    """Listing cameras loaded OpenCV on the Mac and held the window 323 ms (SC-E2SLME), for nothing."""
    from sprigcast.sources import camera

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(avfoundation, "list_devices", lambda fresh=False: ([], []))
    monkeypatch.setattr(camera, "_cv2", lambda: (_ for _ in ()).throw(AssertionError("OpenCV loaded")))
    assert camera.list_cameras() == []
