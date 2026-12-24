"""Tools › Plugins (0.7 batch 2): Store, Your Plugins and a page per added plugin, in one rail window."""
import os
import shutil

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _window(tmp_path, ids=("fan_crown",)):
    from PySide6.QtWidgets import QWidget

    from sprigcast import plugin_store
    from sprigcast.core.scene import Canvas, Scene, SceneCollection
    from sprigcast.plugins import PluginReport

    for i in ids:
        shutil.copy(plugin_store.STORE_DIR / f"{i}.py", tmp_path / f"{i}.py")
    win = QWidget()
    win.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                                     scenes=[Scene(id="b1", name="Gameplay", canvas="horizontal", kind="show")])
    win.plugins_dir, win.plugin_report = tmp_path, PluginReport()
    win.streaming = win.recording = None
    return win


def _wait(w, until, seconds=5.0):
    import time

    from PySide6.QtWidgets import QApplication

    end = time.time() + seconds
    while not until() and time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def test_each_added_plugin_gets_a_page_in_the_rail_once_the_store_is_read(tmp_path):
    _app()
    from sprigcast.app.plugins_window import PluginsWindow

    w = PluginsWindow(_window(tmp_path))
    w.show()
    _wait(w, lambda: w.store is not None)
    assert w.store is not None and "p:fan_crown" in w.keys and w.keys[:2] == ["store", "yours"]
    w.open_page("p:fan_crown")
    assert w.current_page() == "p:fan_crown"
    w.open_page("yours")
    from PySide6.QtWidgets import QPushButton

    opens = [b for b in w.findChildren(QPushButton) if b.objectName() == "openPlugin"]
    assert len(opens) == 1
    opens[0].click()
    assert w.current_page() == "p:fan_crown"
    w.done(0)


def test_a_plugin_added_in_the_store_joins_the_rail_and_a_removed_one_leaves(tmp_path):
    _app()
    from sprigcast.app.plugins_window import PluginsWindow

    win = _window(tmp_path, ids=())
    w = PluginsWindow(win)
    w.show()
    _wait(w, lambda: w.store is not None)
    assert not any(k.startswith("p:") for k in w.keys)
    w.store.finish()
    w.store.install(next(p for p in w._known[0] if p.id == "fan_crown"))
    _wait(w, lambda: "p:fan_crown" in w.keys)
    assert "p:fan_crown" in w.keys and w._row_of("p:fan_crown") is not None
    w._remove(w._plugin("fan_crown"))
    _wait(w, lambda: "p:fan_crown" not in w.keys)
    assert "p:fan_crown" not in w.keys and w._row_of("p:fan_crown") is None
    w.done(0)
