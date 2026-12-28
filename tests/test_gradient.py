"""Gradients in the Color source (sources/color.py), and the old Gradient plugin's sources becoming Colors."""

import json

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core.scene import SceneCollection, SourceConfig
from sprigcast.core.source import create_source
from sprigcast.sources.color import ColorSource, from_gradient, gradient_picture

OLD = {"shape": "round", "start_color": "#ffd23f", "middle_color": "#ff8c42", "end_color": "#1a0f2e", "angle": 45,
       "width": 1280, "height": 720}


def test_straight_fades_from_the_start_color_to_the_end_color_along_the_angle():
    down = gradient_picture({"color": "#ff0000", "end_color": "#0000ff", "angle": 90, "width": 1920, "height": 1080})
    assert down.shape == (144, 256, 4) and down.dtype == np.uint8  # small, in the picture's shape
    assert down[0, 0, 0] > 250 and down[-1, 0, 2] > 250  # red at the top, blue at the bottom
    assert (down[:, 0] == down[:, -1]).all()  # the same all the way across
    assert abs(int(down[72, 100, 0]) - int(down[72, 100, 2])) <= 4  # half way: half of each
    across = gradient_picture({"color": "#ff0000", "end_color": "#0000ff", "angle": 0, "width": 1920, "height": 1080})
    assert across[0, 0, 0] > 250 and across[0, -1, 2] > 250 and (across[0] == across[-1]).all()
    slant = gradient_picture({"color": "#ff0000", "end_color": "#0000ff", "angle": 45, "width": 1000, "height": 1000})
    assert slant[0, 0, 0] > 250 and slant[-1, -1, 2] > 250  # corner to corner
    assert abs(int(slant[0, -1, 0]) - int(slant[-1, 0, 0])) <= 1  # the other two corners match


def test_round_fades_out_from_the_middle_and_a_middle_color_sits_half_way():
    out = gradient_picture({"fill": "round", "color": "#ffffff", "end_color": "#000000", "width": 800, "height": 800})
    assert out[128, 128, 0] > 250 and out[0, 0, 0] < 5 and out[128, 0, 0] == out[0, 128, 0]
    three = gradient_picture({"color": "#ff0000", "middle_color": "#00ff00", "end_color": "#0000ff", "angle": 0,
                              "width": 512, "height": 64})
    assert three[0, 0].tolist()[:3] == [254, 1, 0] or three[0, 0, 0] > 250
    assert three[0, 128, 1] > 250 and three[0, -1, 2] > 250
    clear = gradient_picture({"color": "#000000ff", "end_color": "#00000000", "angle": 90, "width": 64, "height": 64})
    assert clear[0, 0, 3] > 250 and clear[-1, 0, 3] < 5  # a color can be see-through


def test_settings_that_arent_right_still_draw():
    out = gradient_picture({"color": "nope", "end_color": "", "angle": "x", "width": "wide", "height": None})
    assert out.shape == (144, 256, 4)
    tiny = gradient_picture({"width": 1, "height": 5000})
    assert tiny.shape == (256, 2, 4)


def test_the_source_sends_a_gradient_only_when_a_setting_changes():
    settings = {"fill": "straight", "width": 1280, "height": 720}
    source = create_source("color", "g1", settings)
    assert source.size == (1280, 720) and source.stretched
    assert source.video_frame().shape == (144, 256, 4) and source.video_frame() is None
    source.update(dict(settings))
    assert source.video_frame() is None  # the same settings again: nothing new
    source.update({**settings, "fill": "round"})
    assert source.video_frame() is not None
    source.update({**settings, "fill": "solid", "color": "#ff0000"})
    assert source.video_frame().shape == (2, 2, 4)  # solid stays a few pixels


def test_a_color_from_before_is_still_solid():
    source = create_source("color", "c1", {"color": "#ff8000", "width": 10, "height": 10})
    assert (source.video_frame() == (255, 128, 0, 255)).all()


def test_an_old_gradient_source_is_a_color_with_the_same_picture():
    config = SourceConfig(id="gradient-1", kind="gradient", name="Backdrop", settings=dict(OLD))
    assert (config.id, config.name, config.kind) == ("gradient-1", "Backdrop", "color")
    assert config.settings == {"fill": "round", "color": "#ffd23f", "middle_color": "#ff8c42", "end_color": "#1a0f2e",
                               "angle": 45, "width": 1280, "height": 720}
    picture = create_source(config.kind, config.id, config.settings).video_frame()
    # (the plugin's own picture of these settings, v70)
    assert [picture[y, x].tolist() for y, x in ((0, 0), (72, 128), (36, 64), (143, 10))] == [[28, 16, 46, 255], [255, 209, 63, 255], [255, 141, 66, 255], [55, 31, 49, 255]]
    bare = from_gradient({})  # one that kept nothing: the plugin's own starting colors
    assert (bare["fill"], bare["color"], bare["end_color"], bare["angle"]) == ("straight", "#3fcf8e", "#1d2a55", 90)


def _garden(path):
    path.write_text(json.dumps({
        "canvases": [{"id": "h", "name": "H", "width": 1920, "height": 1080}],
        "sources": [{"id": "gradient-1", "kind": "gradient", "name": "Backdrop", "settings": OLD}],
        "scenes": [{"id": "s", "name": "S", "canvas": "h", "items": [{"source": "gradient-1"}]}],
        "active_scenes": {"h": "s"}}), encoding="utf-8")
    return SceneCollection.load(path)


def test_the_added_plugin_is_removed_and_its_gradients_stay_on_screen(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin_store, "PLUGINS_DIR", None)
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "gradient.py").write_text("PLUGIN = {'id': 'gradient', 'version': 70}\n", encoding="utf-8")
    plugin_store.refresh_installed(plugins)
    assert not (plugins / "gradient.py").exists() and plugin_store.built_in_had(plugins) == ["gradient"]
    garden = _garden(tmp_path / "garden.json")
    assert plugin_store.adopt_built_in(garden) == ["Backdrop"]
    assert garden.scenes[0].items[0].visible and garden.sources[0].kind == "color"
    assert plugin_store.adopt_built_in(garden) == []  # once
    garden.save(tmp_path / "garden.json")
    assert plugin_store.adopt_built_in(SceneCollection.load(tmp_path / "garden.json")) == []


def test_a_gradient_that_never_showed_stays_hidden(tmp_path, monkeypatch):
    """The plugin was never added on this PC, so the source drew nothing: it mustn't start covering what's under it."""
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    monkeypatch.setattr(plugin_store, "PLUGINS_DIR", None)
    plugin_store.refresh_installed(plugins)
    garden = _garden(tmp_path / "garden.json")
    assert plugin_store.adopt_built_in(garden) == ["Backdrop"] and not garden.scenes[0].items[0].visible
    garden.scenes[0].items[0].visible = True  # shown by hand: it stays
    garden.save(tmp_path / "garden.json")
    again = SceneCollection.load(tmp_path / "garden.json")
    assert plugin_store.adopt_built_in(again) == [] and again.scenes[0].items[0].visible


def test_an_app_can_set_a_gradient():
    good = {"fill": "straight", "color": "#112233", "middle_color": "", "end_color": "#445566", "angle": 45}
    assert ColorSource.check_settings(None, dict(good)) == good
    for bad in ({"fill": "wavy"}, {"end_color": "blue"}, {"angle": 400}, {"angle": True}, {"middle_color": 5}):
        with pytest.raises(ValueError):
            ColorSource.check_settings(None, bad)
