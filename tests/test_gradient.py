"""Gradient (store/gradient.py): a background that fades between colors."""

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core.source import create_source

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def gradient(tmp_path):
    plugins = tmp_path / "plugins"
    store = next(p for p in plugin_store.catalog() if p.id == "gradient")
    assert plugin_store.install(plugins, store) is None
    import sys

    yield sys.modules["sprigcast_plugin_gradient"]
    plugin_store.remove(plugins, "gradient")


def test_straight_fades_from_the_start_color_to_the_end_color_along_the_angle(gradient):
    down = gradient.picture({"start_color": "#ff0000", "end_color": "#0000ff", "angle": 90, "width": 1920, "height": 1080})
    assert down.shape == (144, 256, 4) and down.dtype == np.uint8  # small, in the picture's shape
    assert down[0, 0, 0] > 250 and down[-1, 0, 2] > 250  # red at the top, blue at the bottom
    assert (down[:, 0] == down[:, -1]).all()  # the same all the way across
    assert abs(int(down[72, 100, 0]) - int(down[72, 100, 2])) <= 4  # half way: half of each
    across = gradient.picture({"start_color": "#ff0000", "end_color": "#0000ff", "angle": 0, "width": 1920, "height": 1080})
    assert across[0, 0, 0] > 250 and across[0, -1, 2] > 250 and (across[0] == across[-1]).all()
    slant = gradient.picture({"start_color": "#ff0000", "end_color": "#0000ff", "angle": 45, "width": 1000, "height": 1000})
    assert slant[0, 0, 0] > 250 and slant[-1, -1, 2] > 250  # corner to corner
    assert abs(int(slant[0, -1, 0]) - int(slant[-1, 0, 0])) <= 1  # the other two corners match


def test_round_fades_out_from_the_middle_and_a_middle_color_sits_half_way(gradient):
    out = gradient.picture({"shape": "round", "start_color": "#ffffff", "end_color": "#000000", "width": 800, "height": 800})
    assert out[128, 128, 0] > 250 and out[0, 0, 0] < 5 and out[128, 0, 0] == out[0, 128, 0]
    three = gradient.picture({"start_color": "#ff0000", "middle_color": "#00ff00", "end_color": "#0000ff", "angle": 0,
                              "width": 512, "height": 64})
    assert three[0, 0].tolist()[:3] == [254, 1, 0] or three[0, 0, 0] > 250
    assert three[0, 128, 1] > 250 and three[0, -1, 2] > 250
    clear = gradient.picture({"start_color": "#000000ff", "end_color": "#00000000", "angle": 90, "width": 64, "height": 64})
    assert clear[0, 0, 3] > 250 and clear[-1, 0, 3] < 5  # a color can be see-through


def test_settings_that_arent_right_still_draw(gradient):
    out = gradient.picture({"start_color": "nope", "end_color": "", "angle": "x", "width": "wide", "height": None})
    assert out.shape == (144, 256, 4)
    tiny = gradient.picture({"width": 1, "height": 5000})
    assert tiny.shape == (256, 2, 4)


def test_the_source_sends_a_picture_only_when_a_setting_changes(gradient):
    source = create_source("gradient", "g1", {"width": 1280, "height": 720})
    assert source.size == (1280, 720) and source.stretched
    assert source.video_frame() is not None and source.video_frame() is None
    source.update({"width": 1280, "height": 720})
    assert source.video_frame() is None  # the same settings again: nothing new
    source.update({"width": 1280, "height": 720, "shape": "round"})
    assert source.video_frame() is not None
