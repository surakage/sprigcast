"""Prism (effects/prism.py): shader looks and shader files as a filter."""

import pytest

from sprigcast import plugin_store
from sprigcast.core import shader_files
from sprigcast.core.filters import fields_for, filter_kind, settings_for, video_effects
from sprigcast.core.looks import FROM_FILE
from sprigcast.core.scene import Filter, SourceConfig

pytest.importorskip("PySide6.QtWidgets")

FILE = """uniform float speed<string label = "Speed"; float minimum = 0.0; float maximum = 4.0; float step = 0.1;> = 1.5;
uniform bool flip = false;
uniform float4 glow_color = {0.0, 1.0, 0.0, 1.0};
float4 mainImage(VertData v_in) : TARGET { return image.Sample(textureSampler, v_in.uv) * speed; }
"""


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def prism(tmp_path, app):
    plugins = tmp_path / "plugins"
    from sprigcast import effects

    assert effects.load("prism") is None  # built in now (user 2026-12-27)
    yield
    effects.unload("prism")


def test_prism_does_nothing_until_it_is_loaded():
    from sprigcast import effects

    effects.unload("prism")  # a window opened by an earlier test loads every built-in filter
    assert filter_kind("shader") is None
    flt = Filter(id="f", kind="shader", name="Prism", settings={"look": "crt"})
    assert video_effects([flt]).shader == ""


def test_a_look_brings_its_own_settings_and_draws_with_them(prism):
    kind = filter_kind("shader")
    assert kind.label == "Shader" and [f.key for f in kind.fields] == ["look", "file"]
    looks = [label for _value, label in kind.fields[0].choices]
    assert looks[:-1] == sorted(looks[:-1]) and looks[-1] == "From a shader file…"  # A to Z, the file last
    fields = fields_for("shader", {"look": "crt"})
    assert [f.label for f in fields[2:]] == ["Curve", "Scan lines", "Glow", "Dark corners"]
    assert all(f.kind == "float" and (f.minimum, f.maximum) == (0.0, 1.0) for f in fields[2:])
    fx = video_effects([Filter(id="f", kind="shader", name="Prism", settings={"look": "crt", "u_curve": 0.5})])
    assert fx.active and fx.shader == "look:crt" and dict(fx.shader_values)["curve"] == (0.5,)
    assert dict(fx.shader_values)["lines"] == (0.35,)  # not set: the look's own number
    retro = fields_for("shader", {"look": "retro"})
    assert [(f.label, f.kind) for f in retro[2:]] == [("Pixel size", "int"), ("Shades", "int"),
                                                      ("Dot pattern", "bool")]


def test_a_streamers_file_shows_its_settings_as_fields(prism, tmp_path):
    path = tmp_path / "mine.shader"
    path.write_text(FILE, encoding="utf-8")
    settings = {"look": FROM_FILE, "file": str(path)}
    fields = fields_for("shader", settings)[2:]
    assert [(f.key, f.label, f.kind) for f in fields] == [("u_speed", "Speed", "float"), ("u_flip", "Flip", "bool"),
                                                          ("u_glow_color", "Glow color", "color")]
    assert settings_for("shader", settings)["u_glow_color"] == "#00ff00"
    fx = video_effects([Filter(id="f", kind="shader", name="Prism", settings={**settings, "u_flip": True})])
    assert fx.shader == str(path) and dict(fx.shader_values)["flip"] == (1.0,)
    nothing = video_effects([Filter(id="f", kind="shader", name="Prism", settings={"look": FROM_FILE, "file": ""})])
    assert not nothing.shader and not nothing.active  # nothing picked yet: the picture as it is


def test_the_filters_window_swaps_the_settings_when_another_look_is_picked(prism, app):
    from sprigcast.app.filters_dialog import FiltersDialog, file_problem

    cam = SourceConfig(id="cam", kind="color", name="Cam")
    dialog = FiltersDialog(cam, lambda save=False: None, None, "video")
    flt = dialog.add("shader")
    app.processEvents()
    assert "u_curve" in dialog.form.getters and "u_bleed" not in dialog.form.getters
    dialog.form.setters["look"]("vhs")
    dialog.form.changed.emit()
    app.processEvents()
    assert "u_bleed" in dialog.form.getters and "u_curve" not in dialog.form.getters
    dialog.form.setters["u_bleed"](0.9)
    dialog.form.changed.emit()
    dialog._reset()
    assert flt.settings["look"] == "vhs" and flt.settings["u_bleed"] == pytest.approx(0.4)  # the look stays picked
    assert file_problem(__file__.replace(".py", ".shader")) == "That file isn't there any more."
    dialog.close()
