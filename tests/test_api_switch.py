"""A bloom put on air by an app (the Stream Deck's Show Bloom key) is handled like a click on it in Live (user
2026-12-17: Stream Deck switches left the vertical canvas and the Sound card on the previous bloom)."""

from __future__ import annotations

import pytest


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(tmp_path, monkeypatch, name):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName(name)
    QSettings().clear()
    col = load_collection(tmp_path / "scenes.json")
    return col, MainWindow(col, tmp_path / "scenes.json")


def test_a_bloom_an_app_puts_on_air_is_picked_with_its_linked_shape(app, tmp_path, monkeypatch):
    from sprigcast.app.control_server import WindowHost
    from sprigcast.control.native import NativeApi

    col, w = _window(tmp_path, monkeypatch, "ApiSwitch")
    try:
        w.show()
        w._set_mode("live")
        brb = next(s for s in col.scenes if s.kind == "show" and s.linked_to is None and s.id != w.selected_scene_id)
        twin = next(s for s in col.scenes if s.linked_to == brb.id)
        NativeApi(WindowHost(w)).run("bloom.show", {"bloom": brb.name})
        assert col.active_scenes[brb.canvas] == brb.id and col.active_scenes[twin.canvas] == twin.id
        assert w.selected_scene_id == brb.id  # as a click in Live: Sound card and previews follow it
        # (Lichen, build 18) and Build's ← Back and the Sound card's This Bloom too, not the earlier bloom
        assert w.last_bloom_id == brb.id
        assert w.sound_strips.here == (set(col.sounds_in(brb.id)) if col.sounds_in(brb.id) is not None else None)
        assert w.previews[twin.canvas].subtitle == "" or twin.name in w.previews[twin.canvas].subtitle
    finally:
        w.close()


def test_one_shape_asked_puts_only_that_shape_on_air(app, tmp_path, monkeypatch):
    from sprigcast.app.control_server import WindowHost
    from sprigcast.control.native import NativeApi

    col, w = _window(tmp_path, monkeypatch, "ApiSwitchShape")
    try:
        w.show()
        w._set_mode("live")
        brb = next(s for s in col.scenes if s.kind == "show" and s.linked_to is None and s.id != w.selected_scene_id)
        twin = next(s for s in col.scenes if s.linked_to == brb.id)
        before = col.active_scenes[twin.canvas]
        NativeApi(WindowHost(w)).run("bloom.show", {"bloom": brb.name, "shape": brb.canvas})
        assert col.active_scenes[brb.canvas] == brb.id and col.active_scenes[twin.canvas] == before
    finally:
        w.close()


def test_a_bloom_picked_in_live_is_what_build_s_sound_card_plays_in(app, tmp_path, monkeypatch):
    """(Dew, build 18) bloom changed in Live, then Build: Leaves said "in Co-Stream 2", Sound "Plays in Test Bloom"."""
    col, w = _window(tmp_path, monkeypatch, "LivePickPlaysIn")
    try:
        w.show()
        w._set_mode("live")
        other = next(s for s in col.scenes if s.kind == "show" and s.linked_to is None and s.id != w.selected_scene_id)
        w._switch_to_scene(other.id)
        w._set_mode("build")
        assert w.last_bloom_id == other.id
        assert w._back_bloom().id == other.id
    finally:
        w.close()
