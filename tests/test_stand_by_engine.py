"""Stand By on stream (user 2026-12-11), Root's side: the card in place of the leaf's picture, sent once; the camera
stays open; source.standBy, the stand-by:<id> hotkey, and a phone's Privacy Pause."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from test_control_api import FakeHost, _collection  # noqa: E402

from sprigcast.control.native import FEATURES, ApiError, NativeApi  # noqa: E402
from sprigcast.core.scene import SourceConfig  # noqa: E402
from sprigcast.render import stand_by_frames  # noqa: E402
from sprigcast.render.engine import Engine as RenderEngine  # noqa: E402

app = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _no_pauses():
    stand_by_frames.PAUSED.clear()
    yield
    stand_by_frames.PAUSED.clear()


def test_the_card_is_sent_once_per_look_and_size():
    cards = stand_by_frames.Cards()
    first = cards.frame("cam", {"stand_by": True, "stand_by_style": "dark", "stand_by_line": "hi"}, (320, 180))
    assert first.shape == (180, 320, 4) and first.flags.c_contiguous
    assert cards.frame("cam", {"stand_by": True, "stand_by_style": "dark", "stand_by_line": "hi"}, (320, 180)) is None
    assert cards.frame("cam", {"stand_by": True, "stand_by_style": "light", "stand_by_line": "hi"}, (320, 180)) \
        is not None
    assert cards.showing("cam") and cards.drop("cam") and not cards.drop("cam")
    assert stand_by_frames.card_size(3840, 2160) == (1920, 1080)  # big leaves: the engine fits it to the box


def test_a_paused_phone_wants_its_card():
    assert not stand_by_frames.wanted({"phone": "abc"}) and stand_by_frames.wanted({"stand_by": True})
    assert stand_by_frames.set_paused("abc", True) and not stand_by_frames.set_paused("abc", True)
    assert stand_by_frames.wanted({"phone": "abc"}) and not stand_by_frames.wanted({"phone": "other"})
    assert stand_by_frames.set_paused("abc", False) and not stand_by_frames.wanted({"phone": "abc"})


def test_stand_by_never_reopens_the_camera():
    from sprigcast.sources.camera import _feed_key

    plain = {"name": "Facecam", "path": "x"}
    assert _feed_key(plain) == _feed_key({**plain, "stand_by": True, "stand_by_style": "bars",
                                          "stand_by_line": "Hamster needs a nap", "stand_by_own": False})


class _Native:
    def __init__(self):
        self.attached, self.uploads = [], []

    def attach_media(self, source_id, player, held=False):
        self.attached.append((source_id, player))
        return player is not None

    def upload(self, source_id, frame, order, size):
        self.uploads.append((source_id, frame.shape, order, size))


class _Camera:
    def __init__(self, player=None):
        self.engine_player, self.settings, self.size = player, {"stand_by": True}, (640, 360)
        self.ticks = self.reads = 0

    def engine_tick(self):
        self.ticks += 1

    def video_frame(self):
        self.reads += 1
        return "a camera picture"


def _engine():
    engine = RenderEngine.__new__(RenderEngine)
    engine._stand_by, engine._held_back, engine._python_drew = stand_by_frames.Cards(), {}, False
    engine.uploaded = []
    engine._upload = lambda compositor, sid, frame, order, layout, held=False: engine.uploaded.append(sid)
    return engine


def test_the_engine_lets_the_player_go_and_shows_the_card_once():
    engine, native = _engine(), _Native()
    camera = _Camera(player=object())
    for _ in range(3):
        engine._stand_by_tick("cam", camera, native, compositor=None)
    assert native.attached == [("cam", None)] * 3  # the engine's player is let go of (it plays on, unseen)
    assert camera.ticks == 3 and camera.reads == 0
    assert native.uploads == [("cam", (360, 640, 4), "BGRA", (640, 360))]  # sent once
    assert engine._held_back["cam"][1] == "BGRA"  # Python's compositor gets it when it draws again
    python_read = _Camera()
    engine._python_drew = True
    engine._stand_by_tick("cam2", python_read, None, compositor=None)
    assert python_read.reads == 1 and engine.uploaded == ["cam2"]  # its own picture taken and dropped


def _camera_host():
    host = FakeHost(_collection())
    host.collection.sources.append(SourceConfig(id="facecam", name="Facecam", kind="camera", settings={"name": "x"}))
    return host


def test_source_stand_by_switches_it_and_says_so():
    host = _camera_host()
    api = NativeApi(host)
    assert api.run("source.standBy", {"source": "Facecam"}) == {"source": "Facecam", "on": True}
    config = host.collection.source("facecam")
    assert config.settings["stand_by"] is True and config.settings["stand_by_line"]  # a joke picked
    assert api.run("source.standBy", {"source": "facecam", "on": True})["on"] is True
    assert api.run("source.standBy", {"source": "facecam"})["on"] is False
    assert host.commits == ["sources", "sources"]  # nothing to save when it already was
    with pytest.raises(ApiError):
        api.run("source.standBy", {"source": "Mic"})
    assert "source.standBy" in FEATURES


def test_the_hotkey_lists_each_camera():
    from sprigcast.app.hotkeys import STAND_BY_PREFIX, actions

    host = _camera_host()
    assert (f"{STAND_BY_PREFIX}facecam", "Facecam: Stand By on / off") in actions(host.collection)
    assert not any(a.startswith(STAND_BY_PREFIX + "mic") for a, _ in actions(host.collection))


def test_privacy_pause_shows_the_card_and_keeps_the_battery(tmp_path, monkeypatch):
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer

    srv = PhoneServer(tmp_path)
    monkeypatch.setattr(phone_camera, "_server", srv)
    host = FakeHost(_collection())
    host.collection.sources.append(SourceConfig(id="phone-1", name="Phone Cam", kind="browser",
                                                settings={"phone": "abc123", "url": ""}))
    api = NativeApi(host)
    api.run("phone.update", {"code": "abc123", "battery": {"pct": 60}})
    assert api.run("phone.update", {"code": "abc123", "paused": True}) == {}
    assert stand_by_frames.wanted(host.collection.source("phone-1").settings)
    assert srv.battery_words("abc123") == "Battery 60%"  # a pause alone leaves the battery as it was
    api.run("phone.update", {"code": "abc123", "paused": False})
    assert not stand_by_frames.wanted(host.collection.source("phone-1").settings)
