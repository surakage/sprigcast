"""SprigCast Camera on Linux (user 2026-12-01: build what Mac and Linux are missing): a v4l2loopback device."""

from __future__ import annotations

import struct
import sys

import numpy as np
import pytest

from sprigcast.output import linux_camera, virtualcam


def test_the_device_is_found_by_its_name(tmp_path, monkeypatch):
    for n, name in ((0, "Integrated Camera"), (2, "OBS Virtual Camera"), (4, "SprigCast Camera")):
        (tmp_path / f"video{n}").mkdir()
        (tmp_path / f"video{n}" / "name").write_text(name + "\n")
    monkeypatch.setattr(linux_camera, "SYS", tmp_path)
    assert linux_camera.device() == "/dev/video4"
    (tmp_path / "video4" / "name").write_text("Something else\n")
    assert linux_camera.device() is None


def test_the_format_asked_for_is_nv12_at_the_camera_size():
    raw = linux_camera.pix_format(1920, 1080)
    assert len(raw) == linux_camera.FORMAT_SIZE == 208
    kind, = struct.unpack_from("<I", raw, 0)
    width, height, fourcc, field, line, size = struct.unpack_from("<6I", raw, 8)
    assert kind == 2 and (width, height) == (1920, 1080) and fourcc.to_bytes(4, "little") == b"NV12"
    assert field == 1 and line == 1920 and size == 1920 * 1080 * 3 // 2
    assert linux_camera.VIDIOC_S_FMT == 0xC0D05605


def test_frames_are_written_once_the_format_is_set(tmp_path, monkeypatch):
    out = tmp_path / "video4"
    out.write_bytes(b"")
    asked = []
    monkeypatch.setattr(linux_camera.fcntl, "ioctl", lambda fd, req, arg: asked.append((req, bytes(arg))))
    block = linux_camera.LoopbackBlock(str(out), size=(4, 2), clock=lambda: 1234)
    assert block.valid and block.wanted() == (4, 2) and block.heartbeat() == 1234
    frame = np.arange(12, dtype=np.uint8)
    assert block.write(4, 2, frame) and block.write(4, 2, frame.tobytes())
    assert len(asked) == 1 and asked[0][0] == linux_camera.VIDIOC_S_FMT  # set once
    assert not block.write(4, 2, b"short")
    block.close()
    assert not block.valid and not block.write(4, 2, frame)
    assert out.read_bytes() == frame.tobytes() * 2


def test_setup_loads_the_module_with_the_name_and_keeps_it():
    script = linux_camera.setup_script()
    assert 'card_label="SprigCast Camera"' in script and "exclusive_caps=1" in script
    assert "/etc/modules-load.d/sprigcast-camera.conf" in script and "v4l2loopback-ctl add" in script


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux's camera")
def test_the_virtual_camera_feeds_the_loopback_device_on_linux(tmp_path, monkeypatch):
    out = tmp_path / "video4"
    out.write_bytes(b"")
    monkeypatch.setattr(linux_camera.fcntl, "ioctl", lambda *a: None)
    monkeypatch.setattr(linux_camera, "device", lambda: str(out))
    assert virtualcam.installed() and virtualcam.supported() == (True, "")

    class Engine:
        taps = []

        def add_frame_tap(self, tap, cb, size):
            self.taps.append((tap, size))

        def remove_frame_tap(self, *a):
            pass

    class Canvas:
        id, width, height, enabled = "horizontal", 1920, 1080, True

    cam = virtualcam.VirtualCamera(Engine(), lambda: [Canvas()])
    assert cam.start()
    cam.poll()
    assert Engine.taps == [("horizontal", (1920, 1080))]
    cam.stop()
    from sprigcast.core import systems

    assert systems.has("virtual_camera")
