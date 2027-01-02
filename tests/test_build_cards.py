"""(user 2026-12-29 "make the inspector one card with the card banner style separating the sections", "also allow it to
scroll", and a bloom's own card) Build's right side: one scrolling card for the picked sprig, a card for the bloom."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import keyring
import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from sprigcast.app import theme
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    theme.apply_theme(qapp)
    QSettings().clear()
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        sources=[SourceConfig(id="c", kind="color", name="Red", settings={"color": "#ff0000"})],
        scenes=[Scene(id="a", name="Game", canvas="horizontal", items=[SceneItem(source="c")]),
                Scene(id="b", name="Chat", canvas="horizontal"), Scene(id="v", name="Tall", canvas="vertical")],
        active_scenes={"horizontal": "a", "vertical": "v"})
    w = MainWindow(col, tmp_path / "scenes.json")
    w.resize(1280, 640)
    w.show()
    w._set_mode("build")
    w._pick_bloom("a")
    yield w
    w.close()
    QSettings().clear()


def _settle():
    for _ in range(5):
        QApplication.processEvents()


def _pick(w):
    w.source_list.setCurrentRow(0)
    w._refresh_properties()
    _settle()


def _wheel(widget):
    from PySide6.QtTest import QTest

    window = widget.window()
    at = widget.mapTo(window, widget.rect().center())
    QTest.wheelEvent(window.windowHandle(), QPointF(at), QPoint(0, -120))  # as a real wheel: ignored, it goes up
    _settle()


def test_the_name_stays_and_the_rows_scroll_under_it(window):
    w = window
    _pick(w)
    scroll = w.prop_scroll
    assert w.prop_head.isVisible() and not scroll.isAncestorOf(w.prop_head) and w.prop_name.text() == "Red"
    assert w.prop_head.kind.text().startswith("Color")
    bar = scroll.verticalScrollBar()
    assert bar.maximum() > 0 and scroll.scrolls and scroll.over.isVisible()  # a short window: the thin bar shows
    right = max(row.mapTo(scroll, QPoint(row.width(), 0)).x() for row in w.place_card.rows if row.isVisible())
    assert right <= scroll.over.x() + 6  # and lies beside the rows, never over a control
    for box in (w.spin["x"], w.spin["w"], w.bounds_mode):  # the wheel over a number or a list scrolls, never changes it
        bar.setValue(0)
        scroll.ensureWidgetVisible(box)
        _settle()
        at = bar.value()
        before = box.value() if hasattr(box, "value") else box.currentIndex()
        _wheel(box)
        assert bar.value() > at and before == (box.value() if hasattr(box, "value") else box.currentIndex())


def test_a_bloom_picked_shows_what_its_menu_has(window):
    w, col = window, window.collection
    _pick(w)
    assert not w.bloom_card.isVisible() and w.leaf_card.isVisible()
    w.source_list.clearSelection()
    w.source_list.setCurrentRow(-1)
    w._refresh_properties()
    _settle()
    assert w.bloom_card.isVisible() and not w.place_card.isVisible() and w.prop_name.text() == "Game"
    assert w.prop_head.kind.text() == "Bloom · 1 sprig"
    assert w.bloom_link_row.isVisible() and not w.bloom_overlay_row.isVisible()  # two canvases, no Overlay yet
    assert "ms" in w.bloom_moves.text()
    on = w.bloom_live.isChecked()
    w.bloom_live.click()
    assert col.scene("a").show_on_live is (not on)
    w.prop_name.setText("Gaming")
    w._on_name_edited()
    assert col.scene("a").name == "Gaming"


def test_clicking_the_open_bloom_leaves_its_sprig_for_the_bloom(window):
    from PySide6.QtTest import QTest

    from sprigcast.app.library import ROLE_ID, ROLE_ROW

    w = window
    _pick(w)
    assert w._item() is not None
    tree = w.scene_tree
    rows = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
    for each in rows:
        rows += [each.child(i) for i in range(each.childCount())]
    row = next(r for r in rows if r.data(0, ROLE_ID) == "a" and r.data(0, ROLE_ROW) not in ("item", "inner", "add"))
    rect = tree.visualItemRect(row)
    QTest.mouseClick(tree.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(rect.left() + 60, rect.center().y()))
    _settle()
    assert w._item() is None and w.bloom_card.isVisible()


def test_a_rows_words_open_it_too(window, monkeypatch):
    """(Dew, build 11) "Acorn Toss Settings" didn't click, only the small arrow at its end."""
    from PySide6.QtTest import QTest

    opened = []
    monkeypatch.setattr(window, "_edit_filters", lambda *a: opened.append("filters"))
    window.prop_filters.clicked.disconnect()
    window.prop_filters.clicked.connect(lambda _=False: window._edit_filters())
    _pick(window)
    words = window.prop_filters_row.label
    at = words.mapTo(window, words.rect().center())
    QTest.mouseClick(window.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    _settle()
    assert opened == ["filters"]


def test_a_slow_switch_between_screens_is_logged_part_by_part(window, qapp, monkeypatch, caplog):
    """(Dew, build 16: the switch to Main held 342 and 922 ms, with no line saying where) a slow switch names its
    parts and how long the window took to lay out and draw after."""
    import logging

    from sprigcast.app import main_window

    monkeypatch.setattr(main_window, "MODE_SLOW_MS", 0)
    with caplog.at_level(logging.INFO, logger="sprigcast.app.main_window"):
        window._set_mode("live")
        import time

        end = time.time() + 2.5
        while time.time() < end and not any(r.getMessage().startswith("mode:") for r in caplog.records):
            qapp.processEvents()
            time.sleep(0.01)
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("mode: the switch to")]
    assert len(lines) == 1, lines
    assert lines[0].startswith("mode: the switch to Live held")
    assert "panels" in lines[0] and "canvas view" in lines[0] and "laying out and drawing" in lines[0]
    assert lines[0].endswith("(slow)")


def test_every_switch_between_screens_is_said_a_quick_one_too(window, qapp, caplog):
    """(Dew, overnight 01-02, G25) a Ctrl+1 left no line: a quick switch is said too, and so is Live when already there."""
    import logging
    import time

    with caplog.at_level(logging.INFO, logger="sprigcast.app.main_window"):
        window._set_mode("live")
        end = time.time() + 2.5
        while time.time() < end and not any(r.getMessage().startswith("mode: the switch") for r in caplog.records):
            qapp.processEvents()
            time.sleep(0.01)
        window._set_mode("live")
    text = caplog.text
    assert "mode: the switch to Live held" in text
    assert "mode: already on Live, nothing to switch" in text


def test_no_text_box_takes_the_keyboard_on_the_way_to_build(window):
    """The bloom's name had a blinking text cursor after a switch to Build (Lichen, build 17): typing would have
    renamed it, and a Display Capture of the window was drawn again for each blink."""
    from PySide6.QtWidgets import QLineEdit, QPushButton, QWidget

    w = window
    w._set_mode("live")
    w.activateWindow()
    _settle()
    # Qt hands it on to the next one in the Tab order as a part hides: here straight to the name
    hides = next(b for b in w.findChildren(QPushButton) if b.isVisible() and b.isEnabled() and b.text() == "Both")
    QWidget.setTabOrder(hides, w.prop_name)
    hides.setFocus()
    w._set_mode("build")
    _settle()
    assert w.prop_name.isVisible() and not isinstance(QApplication.focusWidget(), QLineEdit)
    w.prop_name.setFocus()  # asked for: it stays
    w._set_mode("build")
    assert w.prop_name.hasFocus()
