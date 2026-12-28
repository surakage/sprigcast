"""(Dew, 0.7 build 6) the Store's "Hold updates while live or recording" switch is a setting, not a result: it
shows with the whole store and leaves while you search or pick a category."""

import os

import pytest


def test_hold_switch_leaves_while_searching(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.plugin_store_page import PluginStorePage
    from sprigcast.plugins import PluginReport

    store = PluginStorePage(tmp_path, PluginReport())
    store.show()
    app.processEvents()
    hold = store._hold_row
    widgets = [hold.itemAt(i).widget() for i in range(hold.count()) if hold.itemAt(i).widget() is not None]
    assert widgets and all(w.isVisibleTo(store) for w in widgets)
    store.search.setText("zzzz")
    store._apply_filter()
    assert not any(w.isVisibleTo(store) for w in widgets)
    store.search.setText("")
    store._apply_filter()
    assert all(w.isVisibleTo(store) for w in widgets)
    store.close()
