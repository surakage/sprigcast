"""Camera move on Linux (user 2026-12-01: Mac and Linux get what Windows has): a webcam's own pan, tilt and zoom
through V4L2's controls."""

from __future__ import annotations

import struct

from sprigcast.core import systems as _systems
from sprigcast.sources import camera_control as cc

REAL_HAS = _systems.has  # taken when the file loads: conftest offers everything during each test


class FakeV4L2:
    """A camera's controls: {control id: (min, max, step, default, value, flags)}."""

    def __init__(self, controls):
        self.controls = controls
        self.set_to = []

    def __call__(self, fd, request, buf):
        if request == cc.VIDIOC_QUERYCTRL:
            cid = struct.unpack_from("<I", buf)[0]
            if cid not in self.controls:
                raise OSError(22, "Invalid argument")
            lo, hi, step, default, _value, flags = self.controls[cid]
            buf[:] = cc._QUERYCTRL.pack(cid, 1, b"Zoom", lo, hi, step, default, flags)
        elif request == cc.VIDIOC_G_CTRL:
            cid = struct.unpack_from("<I", buf)[0]
            buf[:] = struct.pack("<Ii", cid, self.controls[cid][4])
        elif request == cc.VIDIOC_S_CTRL:
            cid, value = struct.unpack("<Ii", bytes(buf))
            self.set_to.append((cid, value))
        return 0


def test_the_ioctl_numbers_are_videodev2s():
    assert cc._QUERYCTRL.size == 68
    assert (cc.VIDIOC_QUERYCTRL, cc.VIDIOC_G_CTRL, cc.VIDIOC_S_CTRL) == (0xC0445624, 0xC008561B, 0xC008561C)
    assert (cc.V4L2_IDS[cc.PAN], cc.V4L2_IDS[cc.TILT], cc.V4L2_IDS[cc.ZOOM]) == (0x009A0908, 0x009A0909, 0x009A090D)


def test_zoom_is_read_and_turned_and_missing_controls_say_so():
    v4l2 = FakeV4L2({cc.V4L2_IDS[cc.ZOOM]: (100, 500, 1, 100, 250, 0),
                     cc.V4L2_IDS[cc.PAN]: (-36000, 36000, 3600, 0, 0, cc.V4L2_CTRL_FLAG_DISABLED)})
    control = cc.LinuxCameraControl(7, ioctl=v4l2)
    assert control.range(cc.ZOOM) == (100, 500, 1, 100)
    assert control.range(cc.PAN) is None  # switched off by the driver
    assert control.range(cc.TILT) is None  # not on this camera
    assert control.get(cc.ZOOM) == 250
    assert control.set(cc.ZOOM, 400) and v4l2.set_to == [(cc.V4L2_IDS[cc.ZOOM], 400)]


def test_a_camera_is_found_by_its_path_or_name_and_one_without_controls_is_none(monkeypatch):
    opened = []

    def opener(path, flags):
        opened.append(path)
        return 9

    monkeypatch.setattr(cc.os, "close", lambda fd: None)
    zoom_only = FakeV4L2({cc.V4L2_IDS[cc.ZOOM]: (100, 500, 1, 100, 100, 0)})
    cams = [cc_dev("Integrated Camera", "/dev/video0"), cc_dev("Logitech BRIO", "/dev/video2")]
    assert cc.open_linux_camera("x", "/dev/video2", opener, ioctl=zoom_only) is not None
    assert opened == ["/dev/video2"]
    assert cc.open_linux_camera("Logitech BRIO", "", opener, cams, zoom_only) is not None
    assert opened[-1] == "/dev/video2"
    assert cc.open_linux_camera("Gone", "", opener, cams, zoom_only) is None
    assert cc.open_linux_camera("x", "/dev/video0", opener, ioctl=FakeV4L2({})) is None  # no pan, tilt or zoom


def cc_dev(name, path):
    from types import SimpleNamespace

    return SimpleNamespace(name=name, path=path)


def test_linux_offers_camera_move(monkeypatch):
    import sys

    from sprigcast.core import systems

    monkeypatch.setattr(systems, "has", REAL_HAS)
    monkeypatch.setattr(sys, "platform", "linux")
    assert systems.has("camera_controls")
    monkeypatch.setattr(sys, "platform", "darwin")
    assert not systems.has("camera_controls")
