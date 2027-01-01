import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(autouse=True)
def _upright_strips(monkeypatch):
    """(0.8) Rows is the first look now; most of these check the upright Faders, picked by hand as before."""
    from sprigcast.app import sound_strips

    monkeypatch.setattr(sound_strips, "DEFAULT_LOOK", "faders")


def test_build_shows_sound_strips_under_the_canvas(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    _app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastStripsTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"}),
                 SourceConfig(id="desk", kind="audio_output", name="Desktop", settings={"device": "default"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal")],
        active_scenes={"horizontal": "a"},
    )
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._refresh_audio()
        strips = w.sound_strips.strips
        assert list(strips) == ["desk", "mic"]  # A to Z
        strips["mic"].fader._set_from(strips["mic"].fader._y(-12.0))
        assert col.source("mic").settings["volume_db"] == pytest.approx(-12.0, abs=1.5)
        assert strips["mic"].db.value() == pytest.approx(-12.0, abs=1.5)  # (0.8) its number box follows the fader
        strips["mic"].db.box.setValue(-7.5)  # a level typed in the box
        assert col.source("mic").settings["volume_db"] == -7.5 and strips["mic"].fader.db == -7.5
        assert strips["mic"].db.unit.text() == "dB"
        strips["mic"].mute.click()
        assert col.source("mic").settings["muted"] is True
        assert w.sound_strips.strips["mic"].db.muted
        strips["mic"].mute.toggle()  # how Windows accessibility (UIA Toggle) presses it: no click
        assert col.source("mic").settings["muted"] is False and not strips["mic"].mute.isChecked()
        strips["mic"].mute.toggle()
        assert col.source("mic").settings["muted"] is True
        w._refresh_audio()  # showing the saved state again changes nothing
        assert col.source("mic").settings["muted"] is True and strips["mic"].mute.isChecked()
        w.sound_strips.set_levels({"desk": (-6.0, -6.0)})
        assert w.sound_strips.strips["desk"].fader.level > 0.8
        # Double-click the name: renamed right there (Enter keeps it, Esc doesn't).
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.mouseDClick(w.sound_strips.strips["mic"].name, Qt.MouseButton.LeftButton)
        editor = w.sound_strips.strips["mic"].editor
        assert editor is not None and editor.text() == "Mic" and editor.selectedText() == "Mic"
        editor.setText("Voice")
        QTest.keyClick(editor, Qt.Key.Key_Escape)
        assert col.source("mic").name == "Mic" and w.sound_strips.strips["mic"].editor is None
        w.sound_strips.strips["mic"].start_rename()
        w.sound_strips.strips["mic"].editor.setText("  Voice  ")
        QTest.keyClick(w.sound_strips.strips["mic"].editor, Qt.Key.Key_Return)
        assert col.source("mic").name == "Voice" and col.source("mic").id == "mic"
        w._refresh_audio()
        assert w.sound_strips.strips["mic"].full_name == "Voice"
        strips = w.sound_strips.strips
        strips["desk"].name.click()  # a click on the name only picks it; the gear opens its pop-up (mockup 41)
        assert w.selected_sound_id == "desk" and w.build_stage.right_stack.currentIndex() == 0
        w.sound_strips.set_open(False)
        assert not w.sound_strips.scroller.isVisibleTo(w) and not QSettings().value("build/sound_strips_open", type=bool)
    finally:
        w.close()
        QSettings().clear()


def test_a_sound_change_updates_in_place_and_refreshes_once(tmp_path, monkeypatch):
    """Muting or a filter edit used to rebuild every strip and Sound card row per change (up to 2 s frozen)."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    _app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastStripsTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"}),
                 SourceConfig(id="desk", kind="audio_output", name="Desktop", settings={"device": "default"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal")],
        active_scenes={"horizontal": "a"},
    )
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._refresh_audio()
        card = w.live_side.sound
        card.set_editing(True)
        strips, rows = dict(w.sound_strips.strips), dict(card.rows)
        refreshes = []
        real = w._refresh_audio
        w._audio_refresh = None  # a timer made while the window opened would call the real one, uncounted
        monkeypatch.setattr(w, "_refresh_audio", lambda: (refreshes.append(1), real()))
        for on in (True, False, True):  # three quick changes
            w._on_audio_changed("mic", {"muted": on})
        assert refreshes == []  # nothing yet: it waits for changes to settle
        for _ in range(50):  # a busy computer can be late with the 0.1 s timer
            QTest.qWait(200)
            if refreshes:
                break
        QTest.qWait(200)  # and no second one follows
        assert refreshes == [1]  # then once
        assert w.sound_strips.strips == strips and card.rows == rows  # the same widgets, updated in place
        assert w.sound_strips.strips["mic"].db.muted
        assert card.notes["mic"].text() == "muted" and card.meters["mic"].muted
    finally:
        w.close()


def test_a_new_sound_keeps_the_other_strips(monkeypatch):
    """PC test 2026-11-17: a sound coming or going made every strip again (0.3 s while live). Now only it."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    mic, desk, music = Sound(id="mic", name="Mic"), Sound(id="desk", name="Desktop"), Sound(id="m", name="Music")
    kinds = {"mic": "audio_input", "desk": "audio_output", "m": "media"}
    strips.show_sound([desk, mic], kinds)
    first = dict(strips.strips)
    strips.show_sound([desk, music, mic], kinds)
    assert strips.strips["desk"] is first["desk"] and strips.strips["mic"] is first["mic"]
    order = [strips.row.itemAt(i).widget() for i in range(strips.row.count() - 1)]
    assert order == [strips.strips["desk"], strips.strips["m"], strips.strips["mic"]]
    strips.show_sound([mic], kinds)
    assert list(strips.strips) == ["mic"] and strips.strips["mic"] is first["mic"]
    assert strips.row.count() == 2  # the strip and the stretch


def test_changes_save_once_they_settle_and_closing_saves_what_waits(tmp_path, monkeypatch):
    """2026-11-17 heavy run: every bloom switch and hotkey wrote the whole garden on the window's thread."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    _app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastStripsTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    path = tmp_path / "scenes.json"
    w = MainWindow(col, path)
    try:
        before = path.read_text(encoding="utf-8") if path.exists() else ""
        col.scenes[0].name = "Renamed"
        w._changed()
        w._changed()
        assert w._save_timer.isActive()
        assert (path.read_text(encoding="utf-8") if path.exists() else "") == before  # not yet
        w._save_pending()  # what closing does
        assert not w._save_timer.isActive()
        assert SceneCollection.load(path).scenes[0].name == "Renamed"
    finally:
        w.close()


def test_gear_clicks_are_logged_and_a_window_opened_early_is_made_whole(tmp_path, monkeypatch, caplog):
    """PC test 2026-11-17: after a relaunch, clicks on the Settings gear did nothing and the log said nothing."""
    import logging

    import keyring
    from PySide6.QtCore import QCoreApplication, QEvent, QPointF, QSettings, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastStripsTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")
    opened = []
    monkeypatch.setattr(w, "_open_settings", lambda *a, **k: opened.append(a))
    try:
        with caplog.at_level(logging.INFO, logger="sprigcast.app.main_window"):
            press = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(5, 5),
                                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            app.sendEvent(w.settings_button, press)
            release = QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(5, 5), QPointF(5, 5),
                                  Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
            app.sendEvent(w.settings_button, release)
            app.processEvents()
        assert "settings: gear pressed" in caplog.text and "settings: gear clicked" in caplog.text
        # PC test, 2026-11-20: about every other click did nothing. The press opens it, once, release or not.
        assert opened == [()] and not w.settings_button.isDown()
        app.sendEvent(w.settings_button, press)  # no release this time (it went elsewhere)
        app.processEvents()
        assert opened == [(), ()]
        w.settings_button.click()  # Space on the button
        assert len(opened) == 3
        w.show_minimized_drawn(settle_ms=10_000)  # a minimized start, still being drawn...
        w.showMaximized()  # ...when another app opens it
        app.processEvents()
        assert w.windowOpacity() == 1.0
        assert not w.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    finally:
        w.close()


def test_a_garden_switch_makes_new_strips_a_few_at_a_time(monkeypatch):
    """PC 2026-11-27: a garden switch made every strip at once and held the window 549 ms."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app import sound_strips
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    sounds = [Sound(id=f"s{i}", name=f"Sound {i}") for i in range(sound_strips.STRIPS_AT_ONCE * 2 + 1)]
    strips.show_sound(sounds, {})
    assert list(strips.strips) == [s.id for s in sounds[:sound_strips.STRIPS_AT_ONCE]]
    import time

    end = time.time() + 5  # (not on screen: its turns come HIDDEN_TURN_MS apart)
    while time.time() < end and len(strips.strips) < len(sounds):
        app.processEvents()
        time.sleep(0.01)
    assert list(strips.strips) == [s.id for s in sounds]
    order = [strips.row.itemAt(i).widget() for i in range(strips.row.count() - 1)]
    assert order == [strips.strips[s.id] for s in sounds]
    # A newer list while a batch waits: the waiting one is dropped
    strips.show_sound(sounds[:2], {})
    app.processEvents()
    assert list(strips.strips) == ["s0", "s1"]


def test_strips_made_a_turn_at_a_time_are_shown_together(monkeypatch):
    """(Dew, build 17 trial) each strip shown on its own turn made the whole window lay out and draw again, 130-170 ms
    a time on a garden switch: the later ones wait hidden and come in together with the last."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app import sound_strips
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.resize(1400, 300)
    strips.show()
    app.processEvents()
    sounds = [Sound(id=f"s{i}", name=f"Sound {i}") for i in range(sound_strips.STRIPS_AT_ONCE + 3)]
    strips.show_sound(sounds, {})
    first = [strips.strips[s.id] for s in sounds[:sound_strips.STRIPS_AT_ONCE]]
    assert all(not strip.isHidden() for strip in first)  # the first few come at once, as before
    strips._next_batch()  # one more turn: made, and held hidden
    later = strips.strips[sounds[sound_strips.STRIPS_AT_ONCE].id]
    assert later.isHidden() and strips._held
    assert not strips.row.isEnabled()  # (Dew, build 17 PC) the row isn't laid out again after each held insert
    for _ in range(6):
        app.processEvents()
    assert list(strips.strips) == [s.id for s in sounds] and not strips._held
    assert all(not strips.strips[s.id].isHidden() for s in sounds)
    assert strips.row.isEnabled()  # laid out once, with the last
    app.processEvents()
    assert all(strips.strips[s.id].width() > 0 and strips.strips[s.id].geometry().isValid() for s in sounds)
    xs = [strips.strips[s.id].geometry().topLeft() for s in sounds]
    assert len(set((p.x(), p.y()) for p in xs)) == len(sounds)  # each in its own place, not piled up
    strips.close()


def test_a_half_screen_card_moves_the_type_up_and_never_squashes_the_pills(monkeypatch):
    """Mac test 2026-12-04: at 840 wide "Find a s…", "All 4", "This Blo…" and "All Types" ran together."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.show_sound([Sound(id="mic", name="Mic"), Sound(id="desk", name="Desktop")],
                      {"mic": "audio_input", "desk": "audio_output"})
    strips.set_where("Starting soon")
    strips.setFixedSize(900, 320)
    strips.show()
    QApplication.processEvents()
    assert not strips.wrapped and strips.finder.layout().indexOf(strips.kind) >= 0  # one row when it fits
    strips.setFixedSize(352, 320)  # its share of a half-screen window
    QApplication.processEvents()
    assert strips.wrapped and strips.finder.layout().indexOf(strips.kind) < 0  # the type sits beside +
    assert strips.head.indexOf(strips.kind) >= 0 and strips.kind.isVisible()
    for chip in strips.chips.values():
        assert chip.width() >= chip.sizeHint().width()  # "This Bloom" whole
    from sprigcast.app.sound_strips import PANE_MARGINS

    assert strips.finder.width() <= strips.width() - PANE_MARGINS[0] - PANE_MARGINS[2]
    strips.setFixedSize(900, 320)
    QApplication.processEvents()
    assert not strips.wrapped and strips.finder.layout().indexOf(strips.kind) >= 0  # and back


def test_the_card_holds_its_height_whatever_shows(monkeypatch):
    """(user 2026-12-04) "empty it grows, when it has a sound it shrinks": "No sound matches." was a line of its own
    under the strips. Now it sits over the strip area, and the card is one height for all, none and no sounds."""
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SHOW_KEY, STRIP_H, TYPE_KEY, SoundStrips

    QSettings().setValue(SHOW_KEY, "all")
    QSettings().setValue(TYPE_KEY, "")
    QSettings().remove("build/sound_look")  # the upright strips (the fixture's first look)
    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.resize(800, 300)
    strips.show()
    kinds = {"mic": "audio_input"}
    strips.show_sound([Sound(id="mic", name="Mic", group="Mic")], kinds)
    app.processEvents()
    with_strip = strips.sizeHint().height()
    strips.search.setText("nothing like this")  # filtered to none
    app.processEvents()
    assert strips.none_found.isVisible()
    assert strips.sizeHint().height() == with_strip
    strips.search.clear()
    strips.show_sound([], {})  # no sounds at all
    app.processEvents()
    # no sounds at all: the strips' room without their scroll bar's (so a 1024x768 window still fits)
    assert strips.empty.isVisible() and strips.sizeHint().height() == with_strip - (strips.scroller.height() - STRIP_H)
    strips.deleteLater()


def test_the_add_button_stays_whole_after_the_look_is_applied():
    """(Lichen, build 16: Build's Sound + cut to 30x18 in a short Vertical window) the bare style's min-height: 0
    undid its fixed size once the look was applied; it keeps 30x30, and a wrapped header gives the room back."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.show_sound([Sound(id=f"s{i}", name=f"Sound {i}") for i in range(3)], {})
    strips.ensurePolished()
    assert strips.add.minimumSizeHint().expandedTo(strips.add.minimumSize()).height() >= 30
    strips._wrap(True)
    assert strips.layout().spacing() == 4
    strips._wrap(False)
    assert strips.layout().spacing() == 10


def test_a_short_window_keeps_sound_open_with_shorter_strips():
    """(user 2026-12-16 "why is this so small", then "scaled for smaller screen ... so that everything is visible") a
    short window keeps Sound open: the strips get shorter (new ones too) and a tall window brings them back."""
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastShortTest")
    QSettings().clear()
    from sprigcast.app import sound_strips
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.show_sound([Sound(id="s0", name="Mic")], {})
    strips.set_short(True)
    assert strips.is_open
    assert strips.strips["s0"].height() == sound_strips.SHORT_STRIP_H
    assert strips.scroller.minimumHeight() < sound_strips.STRIP_H  # (taller only when the card has room)
    strips.show_sound([Sound(id="s0", name="Mic"), Sound(id="s1", name="Desktop")], {})
    assert strips.strips["s1"].height() == sound_strips.SHORT_STRIP_H  # made while short
    strips.set_short(False)
    assert {s.height() for s in strips.strips.values()} == {sound_strips.STRIP_H}
    assert strips.is_open


def test_folding_in_a_narrow_card_keeps_the_search_on_its_own_line():
    """(Lichen, build 18) fold Sound in a short Vertical window, open it again: the search and This Bloom / All
    Types came back cut. Folded, they measure nothing, so the header isn't refit until Sound opens again."""
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastFoldTest")
    QSettings().clear()
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.show_sound([Sound(id="mic", name="Mic"), Sound(id="desk", name="Desktop")],
                      {"mic": "audio_input", "desk": "audio_output"})
    strips.set_where("Starting soon")
    strips.setFixedSize(352, 320)
    strips.show()
    app.processEvents()
    assert strips.wrapped
    strips.set_open(False)
    strips.setFixedSize(352, 120)  # the stage gives the folded card less room
    app.processEvents()
    assert strips.wrapped  # left as it was while nothing shows to measure
    strips.set_open(True)
    app.processEvents()
    assert strips.wrapped and strips.finder.geometry().right() <= strips.width()
    for chip in strips.chips.values():
        assert chip.width() >= chip.sizeHint().width()
    strips.deleteLater()


def test_a_short_window_keeps_the_search_on_the_title_line_when_a_snug_row_fits():
    """(user 2026-12-17, build 19: the Vertical canvas still small in a short window) a short window's Sound card keeps
    its search on the title's line, a little narrower with closer gaps, so the canvas gets that line's height; a
    card too narrow even so still wraps, and a tall window brings the roomy row back."""
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastSnugTest")
    QSettings().clear()
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.show_sound([Sound(id="mic", name="Mic"), Sound(id="desk", name="Desktop")],
                      {"mic": "audio_input", "desk": "audio_output"})
    strips.set_where("Starting soon (vertical)")
    strips.show()
    need = None
    for width in range(700, 300, -4):  # the narrowest card the roomy row fits
        strips.setFixedSize(width, 300)
        app.processEvents()
        if strips.wrapped:
            need = width + 4
            break
    assert need is not None
    strips.setFixedSize(need - 24, 300)  # a little narrower than the roomy row needs
    app.processEvents()
    assert strips.wrapped
    strips.set_short(True)
    app.processEvents()
    assert not strips.wrapped and strips.search.width() >= 110  # one line, "Find a sound" whole
    assert strips.finder.geometry().right() <= strips.add.geometry().left()
    for chip in strips.chips.values():
        assert chip.width() >= chip.sizeHint().width()
    strips.setFixedSize(300, 300)
    app.processEvents()
    assert strips.wrapped  # too narrow even snug
    strips.set_short(False)
    strips.setFixedSize(need + 40, 300)
    app.processEvents()
    assert not strips.wrapped and strips.search.maximumWidth() == 172
    strips.deleteLater()


def test_a_short_window_puts_sound_beside_a_tall_canvas_as_rows(tmp_path, monkeypatch):
    """(user 2026-12-19) a short window: Horizontal keeps Sound under the canvas; Vertical puts it at the side,
    its strips as rows with a fader left to right, and its search, picks and type as icons."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastStripsSideTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="mic", kind="audio_input", name="Mic", settings={"device": "default"})],
        scenes=[Scene(id="a", name="A", canvas="horizontal"), Scene(id="b", name="B", canvas="vertical")],
        active_scenes={"horizontal": "a", "vertical": "b"},
    )
    w = MainWindow(col, tmp_path / "scenes.json")
    try:
        w._refresh_audio()
        w._set_mode("build")
        w.resize(1085, 690)
        w.show()
        app.processEvents()
        sound, stage = w.sound_strips, w.build_stage
        assert not stage.sound_beside and not sound.side  # Horizontal: under the canvas
        w.canvas_tabs.setCurrentIndex(1)
        app.processEvents()
        assert stage.sound_beside and sound.side
        strip = sound.strips["mic"]
        assert strip.row_mode and strip.fader.across
        # (Petal, 2026-12-29) the same rows as under the canvas, in one column; the icon mutes
        assert strip.in_grid and sound.row.cells(sound.scroller.viewport().width())[0] == 1
        strip.mute.click()
        assert col.source("mic").settings.get("muted") is True
        strip.mute.click()
        assert not col.source("mic").settings.get("muted")
        assert sound.chips["all"].text() == "" and not sound.chips["all"].icon().isNull()
        assert sound.kind.text() == "" and sound.find_button.isVisible() and not sound.search.isVisible()
        fader = strip.fader
        fader.resize(200, 28)
        fader._set_from(fader._y(-12.0))  # the same travel, lying down
        assert col.source("mic").settings["volume_db"] == pytest.approx(-12.0, abs=1.5)
        w.canvas_tabs.setCurrentIndex(0)
        app.processEvents()
        assert not stage.sound_beside and not sound.side and not strip.row_mode
        assert sound.icons and sound.chips["all"].text() == ""  # a short window: icons under the canvas too
        w.canvas_tabs.setCurrentIndex(1)
        w.resize(1440, 900)  # a tall window: under the canvas again, with words
        app.processEvents()
        assert not sound.side and not sound.icons and sound.chips["all"].text().startswith("All")
        assert sound.search.isVisible() and not sound.find_button.isVisible()
    finally:
        w.close()
        w.deleteLater()


def test_rows_and_faders_by_right_click_and_the_sounds_out_of_view(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.sound_strips import LOOK_KEY, SLIM_LEAST, SLIM_MOST, SoundStrips

    app = QApplication.instance() or QApplication([])
    QSettings().clear()
    strips = SoundStrips(lambda *_: None, lambda *_: None)
    sounds = [SimpleNamespace(id=f"s{i}", name=f"Sound {i}", volume_db=0.0, muted=i == 0, group="Game", filters=[])
              for i in range(9)]
    strips.resize(500, 260)  # (Slimmest) nine thin columns need about 660 px: some scroll out of view
    strips.show()

    def settle():
        for _ in range(12):
            app.processEvents()

    strips.show_sound(sounds, {})
    settle()
    strips._pick("all")
    settle()
    assert strips.look == "faders" and strips.rest.text().startswith("+")
    assert len({s.width() for s in strips.strips.values()}) == 1
    assert SLIM_LEAST <= strips.strips["s1"].width() <= SLIM_MOST  # (Slimmest) shared evenly, scrolling below the least
    menu = strips._look_menu()
    assert [a.text() for a in menu.actions() if a.isCheckable()] == ["Rows", "Faders", "Show Quiet Sounds"]
    strips.set_look("rows")
    settle()
    assert QSettings().value(LOOK_KEY) == "rows"
    first, second, third = (strips.strips[f"s{i}"].geometry() for i in range(3))
    # (0.8) lines run down each column, then the next; each as wide as the next
    assert first.left() == second.left() and second.top() > first.bottom() and first.width() == second.width()
    strips.set_quiet(False)  # the muted one waits under +N
    settle()
    assert strips.strips["s0"].isHidden()
    strips.show_sound(sounds[:2], {})
    settle()
    assert strips.rest.text() == "+1"
    strips.rest.click()
    settle()
    assert not strips.strips["s0"].isHidden() and strips.rest.isHidden()
    QSettings().clear()
    strips.close()


def test_an_empty_card_has_a_green_add_a_sound():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.sound_strips import SoundStrips

    asked = []
    card = SoundStrips(lambda *a: None, lambda *a: None, lambda sid, at: asked.append(sid))
    assert card.empty_words.text().startswith("No Sounds Yet")
    card.empty_add.click()
    assert asked == [None]  # the same sheet as the + beside Sound


def test_rows_come_first_as_flat_lines_down_each_column(monkeypatch):
    """(0.8, Petal pc-08) a garden that never picked a look gets the low pane of fader lines: one line per sound,
    down each column then the next, every line as wide as the next, with a hairline between columns."""
    from types import SimpleNamespace

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import sound_strips

    monkeypatch.setattr(sound_strips, "DEFAULT_LOOK", "rows")
    app = QApplication.instance() or QApplication([])
    QSettings().clear()
    strips = sound_strips.SoundStrips(lambda *_: None, lambda *_: None)
    sounds = [SimpleNamespace(id=f"s{i}", name=f"Sound {i}", volume_db=0.0, muted=False, group="Game", filters=[])
              for i in range(9)]
    strips.resize(1200, 200)
    strips.show()
    strips.show_sound(sounds, {})
    strips._pick("all")
    for _ in range(12):
        app.processEvents()
    assert strips.look == "rows"
    boxes = [strips.strips[f"s{i}"].geometry() for i in range(9)]
    assert boxes[1].left() == boxes[0].left() and boxes[1].top() > boxes[0].bottom()  # down the column
    columns = len({b.left() for b in boxes})
    assert max(b.width() for b in boxes) - min(b.width() for b in boxes) <= 1 and columns >= 2
    assert all(b.height() <= sound_strips.ROW_MOST for b in boxes)
    assert len(strips.row.lines_x) == columns - 1
    strips.close()


def test_the_titles_row_is_only_fitted_again_when_something_changed(monkeypatch):
    """(Dew, PC build 12) every fit moved the row's parts away and back, and each move had Qt lay out the whole window:
    1172 ms in the middle of a garden switch. The same row again moves nothing; a change still fits as from scratch."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.show_sound([Sound(id="a", name="Mic"), Sound(id="b", name="Desktop")], {"a": "audio_input"})
    strips.show()
    moves = []
    for name in ("_wrap", "_kind_up", "_snug"):
        real = getattr(SoundStrips, name)
        monkeypatch.setattr(SoundStrips, name, lambda self, on, r=real: (moves.append(1), r(self, on)))

    def laid():
        return (strips.wrapped, strips.finder.layout().indexOf(strips.kind) < 0, getattr(strips, "_snugged", False),
                strips.kind.isVisible(), strips.finder.isVisible())

    seen = set()
    for width in (1400, 800, 700, 600, 540, 700, 900, 1400, 540):
        strips.resize(width, 300)
        app.processEvents()
        kept = laid()
        seen.add(kept)
        moves.clear()
        strips.set_where("Gaming")
        assert not moves
        strips._fitted = None
        strips._fit_head()
        assert moves and laid() == kept, width
    assert len(seen) > 1  # it did wrap on the way
    strips.hide()


def test_a_garden_switch_makes_its_strips_after_its_own_redraw():
    """The switch's own turn makes none, never says "No Sounds Yet", and a call on the way (Rename, a new sound)
    leaves every strip there once, in order."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    strips.resize(1200, 300)
    strips.show_sound([Sound(id="old", name="Old")], {})
    strips.show()
    old = strips.strips["old"]
    new = [Sound(id=f"n{i}", name=f"Sound {i}") for i in range(7)]
    strips.start_later = True
    strips.show_sound(new, {})
    # none made: the old garden's strip, of the same type, shows the first new sound
    assert strips.strips == {"n0": old} and old.sound_id == "n0" and old.full_name == "Sound 0"
    assert strips.empty.isHidden() and strips.chips["all"].text() == "All 7"
    app.processEvents()
    assert strips.strips
    more = [Sound(id="first", name="A First"), *new]
    strips.show_sound(more, {})
    for _ in range(12):
        app.processEvents()
    want = [s.id for s in more]
    assert list(strips.strips) == want
    assert [w.sound_id for i in range(strips.row.count()) if (w := strips.row.itemAt(i).widget())] == want
    assert not strips.empty.isVisible() and strips.kind_actions[""] is not None
    strips.show_sound([], {})
    assert not strips.empty.isHidden() and not strips.strips
    strips.hide()


def test_a_garden_switch_reuses_strips_of_the_same_type():
    """(Dew, PC build 14) each new strip going into the row held the window 367-456 ms on a switch to Main: a strip
    of the old garden shows a new sound of its type instead; other types and sound files get new ones."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    opened = []
    strips = SoundStrips(lambda *a: None, opened.append)
    strips.resize(1200, 300)
    strips.show_sound([Sound(id="mic", name="Mic"), Sound(id="song", name="Song")],
                      {"mic": "audio_input", "song": "media"})
    strips.show()
    mic, song = strips.strips["mic"], strips.strips["song"]
    strips.start_later = True
    strips.show_sound([Sound(id="desk", name="Desktop"), Sound(id="voice", name="Voice", volume_db=-6.0)],
                      {"desk": "audio_output", "voice": "audio_input"})
    assert strips.strips == {"voice": mic}
    assert mic.full_name == "Voice" and mic.fader.db == -6.0 and mic.more.accessibleName().endswith("Voice")
    mic.more.click()
    assert opened == ["voice"]
    for _ in range(6):
        app.processEvents()
    assert list(strips.strips) == ["desk", "voice"] and strips.strips["voice"] is mic
    assert strips.strips["desk"] is not song and strips.strips["desk"].kind == "audio_output"
    assert [w for i in range(strips.row.count()) if (w := strips.row.itemAt(i).widget())] == \
        [strips.strips["desk"], mic]
    strips.hide()


def test_a_folded_sound_card_gives_its_room_to_the_canvas(tmp_path, monkeypatch):
    """(Lichen, Linux build 13 at 1280x800) folding Sound left an empty full-height card with its title in the
    middle: folded it is one row, and Build's canvas card grows into the room."""
    import time

    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastFoldTest")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          sources=[SourceConfig(id="mic", kind="audio_input", name="Mic")],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    w = MainWindow(col, tmp_path / "scenes.json")

    def pump(s=0.4):
        end = time.time() + s
        while time.time() < end:
            app.processEvents()

    try:
        w.resize(1280, 800)
        w.show()
        w.sound_strips.set_open(True)
        pump()
        card_open, sound_open = w.build_stage.card.height(), w.sound_strips.height()
        w.sound_strips.set_open(False)
        pump()
        assert w.sound_strips.height() <= w.sound_strips.head.sizeHint().height() + 24 < sound_open
        assert w.build_stage.card.height() > card_open
        w.sound_strips.set_open(True)
        pump()
        assert w.sound_strips.height() == sound_open and w.build_stage.card.height() == card_open
    finally:
        w.close()
        QSettings().clear()


def test_a_flat_strips_mute_takes_clicks_around_it():
    """(Petal, build 16) the flat strip's Mute, gear and Play took clicks on only 20 x 20: up to 32 x 32 now."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import Strip

    app = QApplication.instance() or QApplication([])
    strip = Strip(Sound(id="mic", name="Mic"), "audio_input", lambda *a: None, lambda *a: None)
    strip._dress(True)
    strip.resize(320, 60)
    strip.show()
    app.processEvents()
    clicks = []
    strip.mute.clicked.connect(lambda: clicks.append("mute"))
    strip.more.clicked.connect(lambda: clicks.append("gear"))
    for button, name in ((strip.mute, "mute"), (strip.more, "gear")):
        box = button.geometry()
        if button.parentWidget() is not strip:
            box.moveTopLeft(button.parentWidget().mapTo(strip, box.topLeft()))
        spots = [QPoint(box.center().x(), box.top() - 3), QPoint(box.center().x(), box.bottom() + 3),
                 QPoint(box.left() - 3, box.center().y()), QPoint(box.right() + 3, box.center().y())]
        spot = next((p for p in spots if strip.rect().contains(p) and strip.childAt(p) is None), None)
        assert spot is not None, name
        QTest.mouseClick(strip, Qt.MouseButton.LeftButton, pos=spot)
        assert clicks[-1:] == [name]
    strip.close()


def test_hidden_strips_after_a_garden_switch_wait_a_little_from_the_first(monkeypatch):
    """(Dew, build 17 trial 2) a switch to Main made Build's first hidden strip straight after the switch, 125 ms on
    top of the switch's own drawing: strips nobody sees wait HIDDEN_TURN_MS from the first one on."""
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    from sprigcast.app import sound_strips
    from sprigcast.app.sound_card import Sound
    from sprigcast.app.sound_strips import SoundStrips

    strips = SoundStrips(lambda *a: None, lambda *a: None)
    assert not strips.isVisible()
    strips.start_later = True  # (a garden switch's own turn)
    strips.show_sound([Sound(id=f"s{i}", name=f"Sound {i}") for i in range(3)], {})
    assert not strips.strips and strips._batch_timer.isActive()
    assert strips._batch_timer.interval() == sound_strips.HIDDEN_TURN_MS
    strips.show()
    strips.start_later = True
    strips.show_sound([Sound(id=f"t{i}", name=f"Sound {i}") for i in range(3)], {})
    assert strips._batch_timer.interval() == 0  # (on screen: no wait)
    strips.close()
