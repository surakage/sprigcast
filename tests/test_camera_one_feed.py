"""Dew, owner's PC, build 19: the HD60 X and the Facecam were each read twice, once for the horizontal canvas's
source and once for the vertical's (four readers, ~40% of a core while live). Only what the feed reads keeps two
sources of one camera apart."""

import logging


def test_two_sources_of_one_camera_share_a_feed_whatever_else_they_set(monkeypatch):
    from sprigcast import sprigcore
    from sprigcast.sources import camera

    monkeypatch.setattr(sprigcore, "use_native_camera", lambda: True)
    h = {"name": "Game Capture HD60 X", "path": "p", "width": 1920, "height": 1080, "fps": 60, "volume": 1.0}
    v = {"name": "Game Capture HD60 X", "path": "p", "width": 1080, "height": 608, "fps": 30, "follows": "camera-1",
         "crop": [0, 0, 0, 0], "mirror": False, "capture_size": [2560, 1440]}
    assert camera._feed_key(h) == camera._feed_key(v)  # capture_size only counts with capture_mode custom
    assert camera._feed_key(h) == camera._feed_key({**h, "name": "Game Capture HD60 X".replace("l", "\u0196")})
    assert camera._feed_key(h) != camera._feed_key({**h, "mirror": True})  # the engine's player mirrors
    assert camera._feed_key(h) != camera._feed_key({**h, "path": "q"})
    custom = {**h, "capture_mode": "custom", "capture_size": [1920, 1080], "capture_fps": 120}
    assert camera._feed_key(custom) != camera._feed_key(h)
    monkeypatch.setenv("SPRIGCAST_CAMERA_FEED_ALL_KEYS", "1")  # as before: every other setting kept them apart
    assert camera._feed_key(h) != camera._feed_key(v)


def test_a_camera_read_a_second_time_says_which_settings_keep_it_apart(monkeypatch, caplog):
    from types import SimpleNamespace

    from sprigcast import sprigcore
    from sprigcast.sources import camera

    monkeypatch.setattr(sprigcore, "use_native_camera", lambda: True)
    a = {"name": "Facecam MK.2", "path": "f", "fps": 60}
    b = {**a, "capture_mode": "custom", "capture_size": [1920, 1080], "capture_fps": 120}
    monkeypatch.setattr(camera, "_feeds", {camera._feed_key(a): SimpleNamespace(id="camera-2")})
    caplog.set_level(logging.INFO, logger=camera.log.name)
    camera._say_why_apart("camera-5", camera._feed_key(b), "Facecam MK.2")
    assert "camera-5: Facecam MK.2 is read a second time (also for camera-2): their capture_fps, capture_mode, " \
           "capture_size differ" in caplog.text


def _fake_feeds(monkeypatch):
    """Feeds that don't open anything: start/stop/widen recorded."""
    from sprigcast.sources import camera

    started = []

    class Feed(camera._Feed):
        def start(self, after=None):
            started.append(self.id)

        def stop(self, wait=True):
            pass

    monkeypatch.setattr(camera, "_Feed", Feed)
    monkeypatch.setattr(camera, "_feeds", {})
    monkeypatch.setattr(camera, "_closing", {})
    return started


def test_an_auto_source_and_a_custom_one_of_one_camera_are_one_reader_in_the_custom_mode(monkeypatch, caplog):
    """Dew, owner's PC, build 21: horizontal Facecam and HD60 X in a Custom device mode, the vertical ones Auto: still
    four readers. Now each camera is read once, in the Custom mode; the Auto source shows it at its own size."""
    from sprigcast import sprigcore
    from sprigcast.sources import camera

    monkeypatch.setattr(sprigcore, "use_native_camera", lambda: True)
    started = _fake_feeds(monkeypatch)
    caplog.set_level(logging.INFO, logger=camera.log.name)
    auto = {"name": "Facecam MK.2", "path": "f", "width": 1080, "height": 608, "fps": 30}
    custom = {"name": "Facecam MK.2", "path": "f", "width": 1920, "height": 1080, "fps": 60, "capture_mode": "custom",
              "capture_size": [1920, 1080], "capture_fps": 60, "capture_format": "nv12"}
    v, h = camera.CameraSource("capture-2", auto), camera.CameraSource("capture-1", custom)
    v.start()
    h.start()
    assert started == ["capture-2"] and v._feed is h._feed  # one reader
    feed = h._feed
    assert feed.settings["capture_mode"] == "custom" and feed.settings["capture_size"] == [1920, 1080]
    assert feed._restart.is_set()  # opened again in the Custom mode
    assert (feed.settings["width"], feed.settings["height"], feed.settings["fps"]) == (1920, 1080, 60)  # widened
    assert "capture-1: shares capture-2's reading of the camera, now in its Custom device mode" in caplog.text
    # Another Custom mode of the same camera still reads it apart.
    other = camera.CameraSource("capture-3", {**custom, "capture_size": [1280, 720]})
    other.start()
    assert other._feed is not feed and started == ["capture-2", "capture-3"]
    # The last of the shared feed's sources gone: both its keys are let go.
    v.stop()
    h.stop()
    assert all(f is not feed for f in camera._feeds.values())
    other.stop()
    assert not camera._feeds


def test_custom_first_then_auto_joins_it(monkeypatch):
    from sprigcast import sprigcore
    from sprigcast.sources import camera

    monkeypatch.setattr(sprigcore, "use_native_camera", lambda: True)
    started = _fake_feeds(monkeypatch)
    custom = {"name": "Game Capture HD60 X", "path": "p", "width": 1920, "height": 1080, "fps": 60,
              "capture_mode": "custom", "capture_size": [2560, 1440], "capture_fps": 60}
    h = camera.CameraSource("capture-4", custom)
    v = camera.CameraSource("capture-2", {"name": "Game Capture HD60 X", "path": "p", "width": 1080, "height": 608,
                                          "fps": 60})
    h.start()
    v.start()
    assert started == ["capture-4"] and v._feed is h._feed and not h._feed._restart.is_set()
    v.stop()
    h.stop()
    monkeypatch.setenv("SPRIGCAST_CAMERA_AUTO_APART", "1")  # off switch: read apart as in build 21
    h.start()
    v.start()
    assert v._feed is not h._feed


def test_a_custom_mode_with_format_automatic_shares_the_same_mode_in_nv12(monkeypatch, caplog):
    """The owner's Facecam, build 21: both canvases' sources Custom 1920x1080 120, nv12 for the horizontal one and
    Automatic for the vertical one, still read twice ("their capture_format differ")."""
    from sprigcast import sprigcore
    from sprigcast.sources import camera

    monkeypatch.setattr(sprigcore, "use_native_camera", lambda: True)
    started = _fake_feeds(monkeypatch)
    caplog.set_level(logging.INFO, logger=camera.log.name)
    base = {"name": "Facecam MK.2", "path": "f", "width": 1920, "height": 1080, "fps": 60, "capture_mode": "custom",
            "capture_size": [1920, 1080], "capture_fps": 120}
    v = camera.CameraSource("capture-3", {**base, "capture_format": "", "width": 1080, "height": 608})
    h = camera.CameraSource("capture-1", {**base, "capture_format": "nv12"})
    v.start()
    h.start()
    assert started == ["capture-3"] and v._feed is h._feed
    assert h._feed.settings["capture_format"] == "nv12" and h._feed._restart.is_set()
    assert "now in its Custom device mode (nv12)" in caplog.text
    # The same size at another rate is another mode: read apart.
    other = camera.CameraSource("capture-5", {**base, "capture_fps": 60})
    other.start()
    assert other._feed is not h._feed
    for s in (v, h, other):
        s.stop()
    assert not camera._feeds
