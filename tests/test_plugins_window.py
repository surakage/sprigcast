"""Tools › Plugins (user 2026-12-27 "the cards", Petal pc-08): Your Plugins as cards with a switch, Settings and a
trash, Get More opening the Store, and a plugin added in the Store joining the cards."""
import os
import shutil

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(tmp_path, ids=("fan_crown",), placed=False):
    from PySide6.QtWidgets import QWidget

    from sprigcast import plugin_store
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig
    from sprigcast.plugins import PluginReport, load_plugins

    for i in ids:
        shutil.copy(plugin_store.STORE_DIR / f"{i}.py", tmp_path / f"{i}.py")
    report = load_plugins(tmp_path) if placed else PluginReport()
    sources, items = [], []
    if placed:
        from sprigcast.core.source import known_kinds, source_class

        kind = next(k for k in known_kinds() if getattr(source_class(k), "__module__", "") == "sprigcast_plugin_fan_crown")
        sources, items = [SourceConfig(id="fc", kind=kind, name="Fan Crown")], [SceneItem(source="fc")]
    win = QWidget()
    win.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)], sources=sources,
                                     scenes=[Scene(id="b1", name="Gameplay", canvas="horizontal", kind="show",
                                                   items=items)])
    win.plugins_dir, win.plugin_report = tmp_path, report
    win.streaming = win.recording = None
    return win


def _wait(w, until, seconds=5.0):
    import time

    from PySide6.QtWidgets import QApplication

    end = time.time() + seconds
    while not until() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def _cards(w):
    return [c for c in w._cards if c.property("plugin")]


def test_your_plugins_are_cards_and_get_more_opens_the_store(tmp_path):
    _app()
    from sprigcast.app.plugins_window import PluginsWindow

    w = PluginsWindow(_window(tmp_path))
    w.show()
    _wait(w, lambda: _cards(w))
    assert w.current_page() == "yours" and not w._side.isVisible()
    assert [c.property("plugin") for c in _cards(w)] == ["fan_crown"]
    card = _cards(w)[0]
    assert card.switch is None  # nothing on screen: no switch it doesn't have
    w.search.setText("zzz")
    assert card.isHidden() and not w._cards[-1].isHidden()  # Get More stays
    w.search.setText("")
    w._cards[-1]._picked()
    assert w.current_page() == "store" and w.pick.value() == "store"
    w.done(0)


def test_the_switch_hides_its_leaves_everywhere(tmp_path):
    _app()
    from sprigcast.app.plugins_window import PluginsWindow

    win = _window(tmp_path, placed=True)
    w = PluginsWindow(win)
    w.show()
    _wait(w, lambda: _cards(w))
    card = _cards(w)[0]
    assert card.switch is not None and card.switch.isChecked()
    assert card.state.text() == "On · Gameplay"
    card.switch.setChecked(False)
    assert not win.collection.scenes[0].items[0].visible and card.state.text() == "Off · Gameplay"
    w.done(0)


def test_a_plugin_added_in_the_store_joins_the_cards_and_a_removed_one_leaves(tmp_path):
    _app()
    from sprigcast.app.plugins_window import PluginsWindow

    w = PluginsWindow(_window(tmp_path, ids=()), "store")
    w.show()
    _wait(w, lambda: w.store is not None)
    w.ensure("yours")
    assert not _cards(w)
    w.store.finish()
    w.store.install(next(p for p in w._known[0] if p.id == "fan_crown"))
    _wait(w, lambda: _cards(w))
    assert [c.property("plugin") for c in _cards(w)] == ["fan_crown"]
    w._ask = False
    w._remove(w._plugin("fan_crown"))
    _wait(w, lambda: not _cards(w))
    assert not _cards(w)
    w.done(0)


def test_no_card_shows_as_a_window_of_its_own(tmp_path):
    """(Dew, build 7) Tools > Plugins blinked white: each new card was shown before it was in the grid, so it came up
    as a small window of its own (some 25 for 0.7 s). No card is ever a window."""
    app = _app()
    from PySide6.QtCore import QEvent, QObject

    from sprigcast.app.plugins_window import PluginsWindow

    windows = []

    class Watch(QObject):
        def eventFilter(self, obj, event):  # noqa: N802
            if event.type() == QEvent.Type.Show and obj.isWidgetType() and obj.isWindow() \
                    and obj.objectName() == "pluginCard":
                windows.append(obj)
            return False

    watch = Watch()
    app.installEventFilter(watch)
    try:
        w = PluginsWindow(_window(tmp_path, ids=("fan_crown", "roll_call")))
        w.show()
        _wait(w, lambda: len(_cards(w)) >= 2)
        w._fill_yours()
        app.processEvents()
        assert not windows and all(c.parentWidget() is not None for c in w._cards)
        w.done(0)
    finally:
        app.removeEventFilter(watch)
