"""(user 2026-12-16) Build: with a sprig open, the Sound panel's chip is This Sprig and lists that sprig's own sounds."""

import os

import pytest

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="game", kind="game_capture", name="Game Capture", settings={"mode": "any"}),
                 SourceConfig(id="game-snd", kind="app_audio", name="Game Capture sound",
                              settings={"capture_of": "game", "group": "Game"}),
                 SourceConfig(id="elgato", kind="camera", name="Elgato", settings={}),
                 SourceConfig(id="elgato-snd", kind="audio_input", name="Elgato Sound",
                              settings={"capture_of": "elgato", "group": "Game", "duck_voice": False}),
                 SourceConfig(id="pc-leaf", kind="scene", name="PC Gaming", settings={"scene": "pc"}),
                 SourceConfig(id="cap-leaf", kind="scene", name="Elgato", settings={"scene": "cap"})],
        scenes=[Scene(id="b1", name="Video Request", canvas="horizontal",
                      items=[SceneItem(source="pc-leaf"), SceneItem(source="cap-leaf")]),
                Scene(id="pc", name="PC Gaming", canvas="horizontal", kind="part", items=[SceneItem(source="game")]),
                Scene(id="cap", name="Elgato", canvas="horizontal", kind="part", items=[SceneItem(source="elgato")])],
        active_scenes={"horizontal": "b1"},
    )


def test_an_open_sprig_shows_only_its_own_sounds(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("sprig-sounds")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    window = MainWindow(_collection(), tmp_path / "scenes.json")
    strips = window.sound_strips
    try:
        assert strips.chips["here"].text() == "This Bloom" and "Video Request" in strips.where.text()
        window.selected_scene_id = "pc"
        assert strips.chips["here"].text() == "This Sprig" and "PC Gaming" in strips.where.text()
        assert strips.here == {"game", "game-snd"}  # never Elgato's sound
        window.selected_scene_id = "cap"
        assert strips.here == {"elgato", "elgato-snd"}  # never the game's
        window.selected_scene_id = "b1"
        assert strips.chips["here"].text() == "This Bloom" and "elgato-snd" in strips.here and "game-snd" in strips.here
    finally:
        window.close()
        window.deleteLater()


def test_plays_in_follows_a_removed_sprig_and_a_garden_switch(tmp_path, monkeypatch):
    """(Dew, build 16) after removing the open sprig, and after a garden switch, Sound's "Plays in" named another bloom
    than Leaves: both now name the bloom picked."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("sprig-sounds")
    QSettings().clear()
    from sprigcast.app import main_window as mw
    from sprigcast.app.main_window import MainWindow

    col = _collection()
    col.scenes.append(Scene(id="b2", name="Work Out", canvas="horizontal", items=[SceneItem(source="cap-leaf")]))
    window = MainWindow(col, tmp_path / "scenes.json")
    strips = window.sound_strips
    try:
        window.last_bloom_id = "b2"
        window.selected_scene_id = "pc"
        monkeypatch.setattr(mw.msgbox, "question", lambda *a, **k: mw.QMessageBox.StandardButton.Yes)
        window._remove_part(window.collection.scene("pc"))
        assert window.selected_scene_id == "b2" and "Work Out" in strips.where.text()
        other = _collection()
        other.scenes[0].name = "Live Gameplay"
        other.scenes.append(Scene(id="b2", name="Just Chatting", canvas="horizontal"))
        window.last_bloom_id = "b2"  # the old garden's bloom; the new one has a bloom by that id too
        window._restore_state(other.model_dump_json(), saved=False, another_garden=True)
        assert window.selected_scene_id == "b1" and window.last_bloom_id == "b1"
        assert "Live Gameplay" in strips.where.text()
    finally:
        window.close()
        window.deleteLater()
