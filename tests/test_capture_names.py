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
    assert "old-cap" in col.sources_left_out() and "mic" not in col.sources_left_out()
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
        assert col.source("named").name == "Web"  # (user 01-02) the sprig's name, whatever the thing was called
        for kind, sound_kind in (("game_capture", "app_audio"), ("capture_card", "audio_input"), ("media", None),
                                 ("browser", None)):
            thing = SourceConfig(id=f"t-{kind}", kind=kind, name=f"Old {kind}")
            col.sources.append(thing)
            if sound_kind:
                col.sources.append(SourceConfig(id=f"s-{kind}", kind=sound_kind, name=f"Old {kind} sound",
                                                settings={"capture_of": thing.id}))
            sprig = Scene(id=f"p-{kind}", name=f"Sprig {kind}", canvas=H, kind="part", items=[SceneItem(source=thing.id)])
            col.scenes.append(sprig)
            w._name_scene(sprig, f"New {kind}")
            assert thing.name == f"New {kind}", kind
            if sound_kind:
                assert col.source(f"s-{kind}").name == f"New {kind} sound", kind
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
    out = col.sources_left_out()
    assert "old-sound" in out and not {"mic", "cap-sound"} & out
    w = mw.MainWindow(col, tmp_path / "s.json")
    try:
        w._audio_shown = None
        w._refresh_audio()
        assert w._sounds_unused >= 1
        shown = {item.id for item in w._audio_shown[0]}
        assert "old-sound" not in shown and "mic" in shown
    finally:
        w.close()


def test_a_sprig_out_of_its_last_bloom_goes_with_what_only_it_used():
    col = _garden()
    col.sources.append(SourceConfig(id="place-8", kind=PART_KIND, name="Window Capture", settings={"scene": "part-8"}))
    col.scene("b").items.append(SceneItem(source="place-8"))
    col.scene("b").items = [i for i in col.scene("b").items if i.source != "place-8"]  # Remove takes it out
    assert col.drop_unused_part("part-20") == []  # still in a bloom
    assert col.drop_unused_part("part-8") == ["Window Capture"]
    assert not any(s.id in ("part-8", "part-9") for s in col.scenes)
    assert not any(c.id in ("old-cap", "place-8") for c in col.sources)
    assert any(c.id == "mic" for c in col.sources)


def test_a_sprig_kept_on_purpose_stays():
    col = _garden()
    col.scene("part-8").folder = "plugins"
    assert col.drop_unused_part("part-8") == []
    col.scene("part-8").folder = None
    col.overlay = "part-8"  # the garden's Overlay: drawn over every bloom
    assert "part-8" in col.parts_in_use() and col.drop_unused_part("part-8") == []
    col.overlay = None
    col.sources.append(SourceConfig(id="sprout-ref", kind="text", name="Note", settings={"sprig": "part-8"}))
    col.scene("b").items.append(SceneItem(source="sprout-ref"))
    assert col.drop_unused_part("part-8") == []  # the garden names it elsewhere


def test_remove_in_build_deletes_the_left_sprig_and_undo_brings_it_back(tmp_path, monkeypatch):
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
    w = mw.MainWindow(col, tmp_path / "s.json")
    try:
        w._pick_bloom("b")
        w._refresh_sources()
        w.source_list.setCurrentRow(0)
        assert w.collection.source(w._item().source).id == "place-20"
        w._remove_item()
        assert not any(s.id == "part-20" for s in w.collection.scenes)
        assert not any(c.id == "cap" for c in w.collection.sources)
        w.undo()
        assert any(s.id == "part-20" for s in w.collection.scenes)
        assert any(c.id == "cap" for c in w.collection.sources)
    finally:
        w.close()


def test_a_sound_left_in_a_sprig_no_bloom_shows_can_be_removed(tmp_path, monkeypatch):
    """(Dew, build 18, G1) a Video sprig removed by an older build left its "Video File" sound, greyed "It's in Video
    File: remove it there" with that sprig in no bloom: Remove takes it out of there too, and Undo brings it back."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("CaptureNamesTest")
    QSettings().clear()
    import sprigcast.app.main_window as mw
    from sprigcast.app.menu_look import V1Menu

    col = _garden()
    col.sources.append(SourceConfig(id="vid", kind="media", name="Video File", settings={"path": "", "only": "video"}))
    col.scenes.append(Scene(id="part-30", name="Video File", canvas=H, kind="part", items=[SceneItem(source="vid")]))
    col.sources.append(SourceConfig(id="mic-held", kind="media", name="Held", settings={"path": ""}))
    col.scene("part-20").items.append(SceneItem(source="mic-held"))  # in a sprig a bloom shows: still greyed
    w = mw.MainWindow(col, tmp_path / "s.json")
    try:
        def remove_of(source_id):
            menu = V1Menu("", w)
            w._fill_sound_menu(menu, source_id)
            return next(a for a in menu.actions() if a.text().endswith("Remove"))

        held = remove_of("mic-held")
        assert not held.isEnabled() and "Game" in held.toolTip()
        left = remove_of("vid")
        assert left.isEnabled()
        left.trigger()
        assert not any(c.id == "vid" for c in w.collection.sources)
        assert not any(s.id == "part-30" for s in w.collection.scenes)
        w.undo()
        assert any(c.id == "vid" for c in w.collection.sources) and any(s.id == "part-30" for s in w.collection.scenes)
    finally:
        w.close()


def test_sprigs_going_names_what_a_remove_would_delete():
    """(Dew G24) the Remove question is told, before anything goes, which sprigs go for good with it."""
    col = _garden()
    before = col.model_dump_json()
    assert col.sprigs_going(["b"]) == ["Game"]  # Main is Game's only bloom
    assert col.sprigs_going(items=[("b", 0)]) == ["Game"]
    assert col.model_dump_json() == before  # only tried on a copy


def test_remove_bloom_names_its_sprigs_deletes_them_and_undo_brings_all_back(tmp_path, monkeypatch):
    """(Dew G24: a bloom's removal deleted its plugin sprigs and their settings without a word) one rule with
    Remove Sprig: the question names the sprigs in no other bloom, they go, and one Undo brings everything back."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("RemoveBloomRule")
    QSettings().clear()
    import sprigcast.app.main_window as mw

    col = _garden()
    col.scenes.append(Scene(id="b2", name="BRB", canvas=H))
    asked = []

    def question(_parent, _title, text, **_kw):
        asked.append(text)
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(mw.msgbox, "question", question)
    w = mw.MainWindow(col, tmp_path / "s.json")
    try:
        monkeypatch.setattr(w, "_remove_where", lambda *a, **k: "here")
        w._pick_bloom("b")
        w._remove_scene()
        assert "Game" in asked[-1] and "Undo" in asked[-1]
        assert not any(s.id in ("b", "part-20") for s in w.collection.scenes)
        assert not any(c.id == "cap" for c in w.collection.sources)
        w.undo()
        assert any(s.id == "b" for s in w.collection.scenes) and any(s.id == "part-20" for s in w.collection.scenes)
        assert any(c.id == "cap" for c in w.collection.sources)
    finally:
        w.close()


def _two_blooms():
    """_garden plus a second bloom "c" that holds a plugin-like sprig (part-30) no other bloom holds."""
    col = _garden()
    col.scenes += [Scene(id="c", name="Games", canvas=H),
                   Scene(id="part-30", name="Acorn Toss", canvas=H, kind="part", items=[SceneItem(source="toss")])]
    col.sources += [SourceConfig(id="toss", kind="text", name="Acorn Toss"),
                    SourceConfig(id="place-30", kind=PART_KIND, name="Acorn Toss", settings={"scene": "part-30"})]
    col.scene("c").items.append(SceneItem(source="place-30"))
    return col


def test_removing_a_bloom_follows_the_one_sprig_rule_and_names_what_went(caplog):
    """Dew, overnight 01-02 (G24): bloom.remove took Test Garden's Acorn Toss and Word Bloom sprigs with their settings
    and said nothing, and skipped the keep rules (folder, Live states, named elsewhere)."""
    import logging

    from test_control_api import FakeHost

    from sprigcast.control.native import NativeApi

    col = _two_blooms()
    assert col.remove_bloom(col.scene("c")) == ["Acorn Toss"]
    assert not any(s.id == "part-30" for s in col.scenes) and not any(c.id == "toss" for c in col.sources)

    col = _two_blooms()
    col.scene("part-30").folder = "plugins"  # filed in a folder: kept
    assert col.remove_bloom(col.scene("c")) == []
    assert any(s.id == "part-30" for s in col.scenes) and any(c.id == "toss" for c in col.sources)

    caplog.set_level(logging.INFO, logger="sprigcast.control.native")
    col = _two_blooms()
    out = NativeApi(FakeHost(col)).run("bloom.remove", {"bloom": "Games"})
    assert out["sprigsRemoved"] == ["Acorn Toss"], out
    assert "bloom.remove took 1 sprig(s) no other bloom held with it" in caplog.text
