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
    assert [d.name for d in audio.list_audio_devices(loopback=True)] == ["BlackHole 2ch"]  # + the default (helper)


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


def test_an_iphone_screen_is_told_from_its_camera():
    """iPhone Screen (user 2026-11-29): the phone's screen over USB is named after the phone; Continuity Camera's
    device ends in "Camera" and stays a camera."""
    assert avfoundation.is_phone_screen("Sam's iPhone")
    assert avfoundation.is_phone_screen("iPad Pro")
    assert not avfoundation.is_phone_screen("Sam's iPhone Camera")
    assert not avfoundation.is_phone_screen("Sam's iPhone Desk View Camera")
    assert not avfoundation.is_phone_screen("FaceTime HD Camera")


def test_an_iphone_screen_asks_only_a_frame_rate():
    assert avfoundation.phone_modes(60) == [{"framerate": "60"}, {"framerate": "30"}]


def test_phone_screen_lists_iphones_on_a_mac(monkeypatch):
    """One Phone Screen for either phone (user 2026-11-29): a Mac's iPhones are listed beside Android phones."""
    from sprigcast.sources import android_screen

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(avfoundation, "phone_screens", lambda quiet=False: ["Sam's iPhone"])
    monkeypatch.setattr(android_screen, "_run", lambda args, timeout=5.0: "List of devices attached\n"
                        "R58M123 device usb:1 model:Galaxy_S21\n")
    phones = android_screen.list_phones("adb")
    assert [p["model"] for p in phones] == ["Galaxy S21", "Sam's iPhone"]
    assert phones[1]["serial"] == android_screen.IPHONE + "Sam's iPhone" and phones[1]["state"] == "device"
    monkeypatch.setattr(sys, "platform", "linux")
    assert android_screen.list_phones("adb") == phones[:1]


def test_phone_screen_shows_an_iphone(monkeypatch):
    import av

    from sprigcast.sources import android_screen

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(avfoundation, "phone_screens", lambda quiet=False: ["Sam's iPhone"])
    frames = []
    for _ in range(3):
        frame = av.VideoFrame(1170, 2532, "yuv420p")
        for plane in frame.planes:
            plane.update(bytes(plane.buffer_size))
        frames.append(frame)

    class Packet:
        def __init__(self, frame):
            self.frame = frame

        def decode(self):
            return [self.frame]

    class Container:
        streams = type("S", (), {"video": [type("V", (), {"codec_context": type("C", (), {"thread_count": 0})()})()],
                                 "audio": []})()
        closed = False

        def demux(self, stream):
            return [Packet(f) for f in frames]

        def close(self):
            Container.closed = True

    asked = []
    monkeypatch.setattr(avfoundation, "open_camera", lambda name, w, h, fps, errors=None: asked.append(name) or Container())
    leaf = android_screen.AndroidScreenSource("phone", {**android_screen.DEFAULTS, "serial": "", "longest": 1280,
                                                        "trim": False})
    assert leaf._iphone() == "Sam's iPhone"
    leaf._stop.set()  # one pass, no retry wait
    leaf._stop.clear()
    leaf._stop.wait = lambda t=None: None
    leaf._run_iphone("Sam's iPhone")
    assert asked == ["Sam's iPhone"] and Container.closed
    assert leaf._waiting and leaf._waiting[-1][4] == (592, 1280)  # fit into Size on its long side, shape kept
    assert "iPhone" in leaf.sound_note


def test_an_iphone_screen_reads_through_nothing_yet_and_backs_off_reopening(monkeypatch):
    """Hawthorn, 0.6 build 5: Phone Screen (USB) closed and reopened an iPhone's screen every ~2.2 s on
    "[Errno 35] Resource temporarily unavailable" (no picture yet), holding the phone's USB link busy."""
    import errno

    from sprigcast.sources import android_screen

    monkeypatch.setattr(sys, "platform", "darwin")
    clock = [0.0]
    monkeypatch.setattr(avfoundation.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(avfoundation.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + 1.0))
    opened = []

    class Container:
        streams = type("S", (), {"video": [type("V", (), {"codec_context": type("C", (), {"thread_count": 0})()})()],
                                 "audio": []})()

        def demux(self, stream):
            if clock[0] >= 3.0:  # 3 s of "nothing yet", then a picture (which ends the test)
                yield type("P", (), {"decode": lambda self: leaf._stop.set() or []})()
                return
            raise OSError(errno.EAGAIN, "Resource temporarily unavailable")
            yield

        def close(self):
            pass

    monkeypatch.setattr(avfoundation, "open_camera", lambda name, w, h, fps, errors=None: opened.append(name) or Container())
    leaf = android_screen.AndroidScreenSource("phone", {**android_screen.DEFAULTS, "serial": "", "longest": 1280,
                                                        "trim": False})
    waits = []
    leaf._stop.wait = lambda t=None: waits.append(t)
    leaf._run_iphone("Sam's iPhone")
    assert opened == ["Sam's iPhone"]  # read through the quiet, not closed and opened again

    class Empty(Container):
        def demux(self, stream):
            raise OSError(errno.EIO, "gone")
            yield

    monkeypatch.setattr(avfoundation, "open_camera", lambda name, w, h, fps, errors=None: Empty())
    leaf._stop.clear()
    for _ in range(6):
        leaf._run_iphone("Sam's iPhone")
    assert waits[-6:] == [4.0, 8.0, 16.0, 30.0, 30.0, 30.0]  # each pictureless open waits longer, up to 30 s


def test_a_quiet_mac_mic_is_waited_on_not_reopened(monkeypatch):
    """Mac, V1 build 6: over 5 s with no sound, the mic was closed and opened again ("microphone stopped", Stream
    Doctor's "lost, retrying") though it worked, and the reopen held the window 1.45 s."""
    import errno

    from sprigcast.sources import audio

    monkeypatch.setattr(sys, "platform", "darwin")
    clock = [0.0]
    monkeypatch.setattr(avfoundation.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(avfoundation.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + 1.0))
    opened = []

    class Container:
        streams = type("S", (), {"audio": [object()]})()

        def demux(self, stream):
            if clock[0] >= 12.0:  # 12 s of quiet, then the sound is back
                yield type("P", (), {"decode": lambda self: src._stop.set() or []})()
                yield type("P", (), {"decode": lambda self: []})()
                return
            raise OSError(errno.EAGAIN, "Resource temporarily unavailable")
            yield

        def close(self):
            pass

    monkeypatch.setattr(avfoundation, "open_microphone", lambda name: opened.append(name) or Container())
    src = audio.MicSource("mic", {"device": "default"})
    src._run()
    assert opened == ["default"]  # kept open through the quiet, not closed and opened again


def test_a_mac_camera_never_loads_opencv(monkeypatch):
    from sprigcast.sources import camera

    monkeypatch.setattr(camera.sys, "platform", "darwin")
    monkeypatch.setattr(camera, "_cv2", lambda: (_ for _ in ()).throw(AssertionError("OpenCV loaded on a Mac")))
    feed = camera._Feed.__new__(camera._Feed)
    feed.status = "opening"
    assert feed._run_opencv(camera.CameraDevice(0, "FaceTime HD Camera", "")) is False
    assert feed.status == "opening"
