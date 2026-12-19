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
