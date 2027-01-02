"""Dew's build 17 trial 2 (Windows): a stray Voices mic box, a wrapped hotkey name, a cut sprig name with no tooltip."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_voices_mic_box_is_in_its_row_before_it_shows(app, monkeypatch):
    """"blink: a stray window shows: QComboBox 200x34, from voices_window._fill_mics" (49 ms on screen)."""
    from PySide6.QtWidgets import QComboBox

    from sprigcast.app import voices_window as vw
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    col.sources += [SourceConfig(id="mic", kind="audio_input", name="Mic"),
                    SourceConfig(id="mic2", kind="audio_input", name="Second Mic")]
    shown_alone = []
    real = QComboBox.setVisible

    def watch(box, on):
        if on and box.parentWidget() is None:
            shown_alone.append(box)
        real(box, on)

    monkeypatch.setattr(QComboBox, "setVisible", watch)
    window = vw.VoicesWindow(col, "store", try_voice=lambda voice, seconds: None)
    try:
        assert window.mic.count() == 3 and not window.mic.isHidden()
        assert not shown_alone
    finally:
        window.close()


def test_a_hotkey_effect_name_stays_on_one_line_and_whole_in_its_tooltip(app):
    """"Sound check (label)" wrapped onto two lines beside its key: one line, cut with …, whole in the tooltip."""
    from sprigcast.app import effect_keys
    from sprigcast.app.hotkeys_dialog import EffectRow

    effect = effect_keys.Effect(action="plugin:freeze:sprig:x", what="freeze", name="Sound check (label) with a long name",
                                kind="text", where="Every Bloom", order=(0,))
    row = EffectRow(effect, "Ctrl+2")
    row.resize(260, 48)
    row.show()
    app.processEvents()
    assert not row.label.wordWrap()
    assert row.label.toolTip() == effect.name
    assert row.label.text() != effect.name and row.label.text().endswith("…")
    assert row.label.fontMetrics().horizontalAdvance(row.label.text()) <= row.label.width()
    row.close()


def test_a_cut_sprig_name_shows_whole_in_its_tooltip(app, monkeypatch):
    """"Sound check (label) (Vert..." in the vertical sprigs list had no way to read it whole."""
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QHelpEvent, QStandardItem, QStandardItemModel
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QStyleOptionViewItem, QToolTip, QTreeView

    from sprigcast.app import library

    model = QStandardItemModel()
    bloom = QStandardItem("Main")
    bloom.setData("bloom", library.ROLE_ROW)
    sprig = QStandardItem()
    name = "Sound check (label) (Vertical) and then some more words"
    sprig.setData("item", library.ROLE_ROW)
    sprig.setData(name, library.ROLE_NAME)
    bloom.appendRow(sprig)
    model.appendRow(bloom)
    view = QTreeView()
    view.setModel(model)
    delegate = library.LibraryDelegate()
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 200, 34)
    option.font = view.font()
    index = model.index(0, 0, model.index(0, 0))
    box = delegate.geometry(option, index)["name"]
    shown = []
    monkeypatch.setattr(QToolTip, "showText", lambda at, text, *a: shown.append(text))
    spot = box.center().toPoint()
    event = QHelpEvent(QEvent.Type.ToolTip, spot, view.mapToGlobal(spot))
    assert delegate.helpEvent(event, view, option, index)
    assert shown == [name]
    sprig.setData("Mic", library.ROLE_NAME)  # (whole already: no tooltip of its own)
    shown.clear()
    delegate.helpEvent(event, view, option, index)
    assert shown == []


def test_a_menu_that_does_not_fit_under_the_pointer_opens_above_it(app, monkeypatch):
    """A plugin sprig's right-click menu opened at the window's top edge instead of at the pointer."""
    from PySide6.QtCore import QPoint, QRect
    from PySide6.QtGui import QCursor

    from sprigcast.app.menu_look import V1Menu

    menu = V1Menu("")
    for i in range(6):
        menu.addAction(f"Row {i}")
    menu.resize(220, 300)
    room = QRect(0, 0, 1920, 1040)
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(400, 900)))
    menu.move(400, 0)  # where a late grown menu was sent: the screen's top
    menu._keep_in(room, menu.geometry())
    assert menu.y() == 900 - 300  # its bottom at the pointer
    monkeypatch.setattr(QCursor, "pos", staticmethod(lambda: QPoint(400, 200)))
    menu.move(400, 0)
    menu._keep_in(room, menu.geometry())
    assert menu.y() == 200  # room under the pointer: under it


def test_the_larger_preview_mark_opens_on_its_press():
    """Four real clicks on the mark did nothing on the PC: it opens on the press, and logs it."""
    import importlib
    import time

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.core.source import Source

    app = QApplication.instance() or QApplication([])
    mod = importlib.import_module("sprigcast.store.countdown")
    cls = next(c for c in vars(mod).values() if isinstance(c, type) and issubclass(c, Source)
               and c.__module__ == mod.__name__ and getattr(c, "steps", None))
    d = SettingsDialog(mod.PLUGIN["name"], dict(cls.defaults), dict(cls.defaults), None, cls=cls, grab=SampleGrab(cls))
    d.show()
    end = time.time() + 0.6
    while time.time() < end:
        app.processEvents()
    QTest.mousePress(d.expand_button, Qt.MouseButton.LeftButton)
    assert getattr(d, "big_preview", None) is not None
    QTest.mouseRelease(d.expand_button, Qt.MouseButton.LeftButton)
    d.close()


def test_the_inspector_refresh_waits_while_build_is_not_seen(app, tmp_path, monkeypatch):
    """(Dew, trial 3) the first garden switch after start held 376 ms in _refresh_properties on Live."""
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.main import load_collection
    from sprigcast.app.main_window import MainWindow

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("Trial2Test")
    QSettings().clear()
    w = MainWindow(load_collection(tmp_path / "scenes.json"), tmp_path / "scenes.json")
    try:
        w.show()
        w._set_mode("live")
        app.processEvents()
        if w.prop_scroll.isVisible():
            pytest.skip("this layout shows the inspector on Live")
        ran = []
        real = w._refresh_properties_now
        monkeypatch.setattr(w, "_refresh_properties_now", lambda: (ran.append(1), real())[1])
        w._refresh_properties()
        assert not ran and w._props_owed
        w._set_mode("build")
        app.processEvents()
        assert ran and not w._props_owed
    finally:
        w.close()


def test_a_hotkeys_search_on_screen_waits_for_a_pause_in_typing(app, monkeypatch):
    """(Dew, trial 3) each letter searched at once: "S" 257 ms, then "Fr" 156 ms, on the PC."""
    import time

    from sprigcast.app import hotkeys_dialog
    from sprigcast.app.hotkeys_dialog import HotkeysPage
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal")])
    page = HotkeysPage(col)
    page.show()
    app.processEvents()
    ran = []
    monkeypatch.setattr(page, "_filter_now", lambda: ran.append(page.search.text()))
    for words in ("S", "So", "Sou"):
        page.search.setText(words)
    app.processEvents()
    assert ran == []
    end = time.time() + 2 * hotkeys_dialog.SEARCH_PAUSE_MS / 1000
    while time.time() < end and not ran:
        app.processEvents()
        time.sleep(0.01)
    assert ran == ["Sou"]  # once, with the words typed
    page.close()


def test_a_blooms_set_a_key_opens_hotkeys_at_its_row():
    """(Dew, build 18, G4) Set a Key… from a bloom's menu opened the top of the whole Hotkeys list."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.hotkeys_dialog import HotkeysPage
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    app = QApplication.instance() or QApplication([])
    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="b", name="Main", canvas="horizontal"),
                                  Scene(id="c", name="Chatting Corner", canvas="horizontal")])
    page = HotkeysPage(col)
    page.show()
    app.processEvents()
    page.find("Chatting Corner")
    app.processEvents()
    shown = [r for c in page.cards.values() for r in c.rows if r.isVisibleTo(page)]
    assert page.search.text() == "Chatting Corner"
    assert shown and all("chatting corner" in getattr(r, "words", "chatting corner") for r in shown)
    assert any(getattr(r, "action", "") .endswith(":c") or "c" == getattr(r, "action", "").split(":")[-1]
               for r in shown), [getattr(r, "action", "") for r in shown]
    assert len(shown) < sum(len(c.rows) for c in page.cards.values())
    page.close()
