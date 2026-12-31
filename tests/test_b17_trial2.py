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
