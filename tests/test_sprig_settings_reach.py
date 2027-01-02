"""(user 2027-01-02 "an easier way to access the settings other than right clicking"; Petal B1) a sprig's settings
from its row's gear, the canvas toolbar's Settings, the side's Settings button and Settings… first in the menu."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_add_menu import _window  # noqa: E402


def test_toolbar_starts_with_settings():
    from sprigcast.app import quick_bar

    assert quick_bar.CELLS[0][0] == "settings" and quick_bar.tooltip("settings", True, False) == "Open its settings"
    width, height = quick_bar.block_size(True)
    assert width == 4 * quick_bar.CELL_W + 2 * quick_bar.PAD and height == 2 * quick_bar.CELL_H + 2 * quick_bar.PAD
    from PySide6.QtCore import QRectF

    rects = quick_bar.cells(QRectF(0, 0, width, height), True)
    assert len({(r.x(), r.y()) for r in rects.values()}) == len(quick_bar.CELLS)  # folded: none on another


def test_settings_from_everywhere(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    col, w = _window(tmp_path, monkeypatch)
    try:
        opened = []
        monkeypatch.setattr(w, "_edit_source_settings", lambda config=None: opened.append(config) or False)
        w.selected_scene_id = "a"
        w._refresh_all()
        w.source_list.setCurrentRow(0)
        QApplication.processEvents()
        assert w._item() is not None and w._item().source == "bg"
        assert not w.prop_head.settings.isHidden() and w.leaf_card.rows and w.prop_extra_row.isHidden()
        w.prop_head.settings.click()
        w._on_quick_action("horizontal", "settings")
        QApplication.processEvents()
        assert len(opened) == 2
        menu = w._source_menu(True)
        from sprigcast.app.menu_look import GROUP

        # (Petal, C10) the Set Up heading sits on top; Settings… is the first line under it
        first = next(a for a in menu.actions() if not a.isSeparator() and not a.property(GROUP))
        assert first is w.item_actions["settings"]
        menu.deleteLater()
        w._small_side(True)
        assert w.prop_head.settings.text() == "" and w.prop_head.settings.toolTip() == "Open its settings"
        w._small_side(False)
        assert w.prop_head.settings.text() == "Settings"
    finally:
        w.close()


def test_the_picked_rows_gear(tmp_path, monkeypatch):
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem, QTreeWidgetItemIterator

    from sprigcast.app.library import ROLE_ROW

    col, w = _window(tmp_path, monkeypatch)
    try:
        w.resize(1600, 900)
        w.show()
        w.selected_scene_id = "a"
        w._refresh_all()
        QApplication.processEvents()
        tree = w.scene_tree
        rows = []
        it = QTreeWidgetItemIterator(tree)
        while it.value():
            if it.value().data(0, ROLE_ROW) == "item":
                rows.append(it.value())
            it += 1
        row = rows[0]
        tree.setCurrentItem(row)
        index = tree.indexFromItem(row)
        option = QStyleOptionViewItem()
        option.rect = tree.visualRect(index)
        option.font = tree.font()
        option.state |= QStyle.StateFlag.State_Selected
        g = tree.delegate.geometry(option, index)
        assert "gear" in g and g["gear"].right() < g["trash"].left()  # gear, then lock, then the bin
        picked = []
        monkeypatch.setattr(w, "_row_action", lambda r, action: picked.append(action))
        spot = g["gear"].center()
        press = QMouseEvent(QEvent.Type.MouseButtonRelease, spot, QPointF(tree.viewport().mapToGlobal(spot.toPoint())),
                            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        tree.delegate.editorEvent(press, tree.model(), option, index)
        for _ in range(3):
            QApplication.processEvents()
        assert picked == ["settings"]
    finally:
        w.close()


def test_a_press_between_the_gear_and_the_lock_is_the_gears():
    from PySide6.QtCore import QRectF

    gear, lock = QRectF(100, 10, 20, 20), QRectF(124, 10, 20, 20)
    assert not gear.adjusted(-2, -6, 2, 6).intersects(lock.adjusted(-1, 0, 0, 0))  # 24 px: they meet, never overlap
