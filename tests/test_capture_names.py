"""(user 2027-01-02, PC trial 6) "there is a rogue capture somewhere ... it shows window capture 2", "even renaming the
window capture the sound stays window capture 2": a sprig no bloom holds kept its name from every new capture, and a
renamed sprig's one capture (its Sound strip) kept the old name."""

from __future__ import annotations

from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SceneItem, SourceConfig

H, V = "horizontal", "vertical"


def _garden():
    """Dew's read of the user's Main garden: "Window Capture" (and its tall twin) in no bloom, a bloom holding
    another capture sprig."""
    col = SceneCollection(
        canvases=[Canvas(id=H, width=1920, height=1080), Canvas(id=V, width=1080, height=1920)],
        scenes=[Scene(id="b", name="Main", canvas=H), Scene(id="bv", name="Main (Vertical)", canvas=V, linked_to="b"),
                Scene(id="part-8", name="Window Capture", canvas=H, kind="part",
                      items=[SceneItem(source="old-cap")]),
                Scene(id="part-9", name="Window Capture (Vertical)", canvas=V, kind="part", shape_of="part-8",
                      items=[SceneItem(source="old-cap")]),
                Scene(id="part-20", name="Game", canvas=H, kind="part", items=[SceneItem(source="cap")])],
        sources=[SourceConfig(id="old-cap", kind="window_capture", name="Window Capture"),
                 SourceConfig(id="cap", kind="window_capture", name="Game"),
                 SourceConfig(id="place-20", kind=PART_KIND, name="Game", settings={"scene": "part-20"}),
                 SourceConfig(id="mic", kind="audio_input", name="Mic")],
        active_scenes={H: "b", V: "bv"})
    col.scene("b").items.append(SceneItem(source="place-20"))
    return col


def test_a_sprig_in_no_bloom_doesnt_hold_its_name():
    col = _garden()
    assert col.parts_in_use() == {"part-20"}
    assert col.free_name("Window Capture", "sprig") == "Window Capture"
    assert col.free_name("Window Capture", "leaf") == "Window Capture"
    assert "mic" in col.sources_in_blooms() and "old-cap" not in col.sources_in_blooms()
    assert col.free_name("Game", "sprig") == "Game 2" and col.free_name("Game", "leaf") == "Game 2"  # in a bloom
    assert col.free_name("Mic", "leaf") == "Mic 2"  # a Sound-area sound always holds its name
    col.scene("b").items.append(SceneItem(source="place-8"))
    col.sources.append(SourceConfig(id="place-8", kind=PART_KIND, name="Window Capture", settings={"scene": "part-8"}))
    assert col.parts_in_use() == {"part-20", "part-8", "part-9"}  # placed again: both shapes hold it
    assert col.free_name("Window Capture", "sprig") == "Window Capture 2"


def test_renaming_a_sprig_renames_its_one_capture_and_its_sound(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("CaptureNamesTest")
    QSettings().clear()
    import sprigcast.app.main_window as mw

    monkeypatch.setattr(mw, "modal", lambda dialog: True)
    col = _garden()
    col.scene("part-20").name = col.source("cap").name = col.source("place-20").name = "Window Capture 2"
    col.sources.append(SourceConfig(id="cap-sound", kind="app_audio", name="Window Capture 2 sound",
                                    settings={"capture_of": "cap"}))
    named = SourceConfig(id="named", kind="window_capture", name="Firefox")
    col.sources.append(named)
    col.scenes.append(Scene(id="part-30", name="Browser", canvas=H, kind="part", items=[SceneItem(source="named")]))
    w = mw.MainWindow(col, tmp_path / "s.json")
    try:
        w._name_scene(col.scene("part-20"), "Gameplay")
        assert col.scene("part-20").name == "Gameplay"
        assert col.source("cap").name == "Gameplay"  # the one thing that carried its name
        assert col.source("cap-sound").name == "Gameplay sound"
        w._name_scene(col.scene("part-30"), "Web")
        assert col.source("named").name == "Firefox"  # a name of its own stays
    finally:
        w.close()


def test_a_capture_in_no_bloom_has_no_sound_strip(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("CaptureNamesTest")
    QSettings().clear()
    import sprigcast.app.main_window as mw

    monkeypatch.setattr(mw, "modal", lambda dialog: True)
    col = _garden()
    col.sources += [SourceConfig(id="old-sound", kind="app_audio", name="Window Capture sound",
                                 settings={"capture_of": "old-cap"}),
                    SourceConfig(id="cap-sound", kind="app_audio", name="Game sound", settings={"capture_of": "cap"})]
    held = col.sources_in_blooms()
    assert {"mic", "cap-sound"} <= held and "old-sound" not in held
    w = mw.MainWindow(col, tmp_path / "s.json")
    try:
        w._audio_shown = None
        w._refresh_audio()
        assert w._sounds_unused >= 1
        shown = {item.id for item in w._audio_shown[0]}
        assert "old-sound" not in shown and "mic" in shown
    finally:
        w.close()
