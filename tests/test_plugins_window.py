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


def test_a_tools_own_window_can_be_used_the_moment_it_opens(tmp_path, monkeypatch):
    # (user 2026-12-28, 0.7 test build 7: "the plugin page stays open and makes it impossible to access the filter
    # gallery until i close the plugin page") Plugins blocks every other window while it's up, so it closes first
    app = _app()
    import sys

    from PySide6.QtCore import QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app import face_filters_window, modal, plugins_window
    from sprigcast.plugins import load_plugins

    win = _window(tmp_path, ids=("critter_faces",))
    win.plugin_report = load_plugins(tmp_path)
    cf = sys.modules["sprigcast_plugin_critter_faces"]
    monkeypatch.setattr(cf, "_file", lambda: tmp_path / "critter-faces.json")
    cf._SAVED.clear()
    win.engine = None
    win.show()
    card = plugins_window.PluginsWindow(win)

    def press():
        _wait(card, lambda: _cards(card))
        button = next(b for b in _cards(card)[0].findChildren(QPushButton) if b.text() == "Filter Gallery")
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        QTimer.singleShot(1500, lambda: card.isVisible() and card.reject())  # (never hangs the run if it stays open)

    QTimer.singleShot(0, press)
    seen = []
    real = modal.alongside
    monkeypatch.setattr(modal, "alongside", lambda name, make: seen.append(app.activeModalWidget()) or real(name, make))
    modal.modal(card)
    _wait(card, lambda: seen)
    assert seen == [None]  # nothing blocks it
    gallery = modal._ALONGSIDE["filter gallery"]
    assert isinstance(gallery, face_filters_window.FaceFiltersWindow) and gallery.isVisible()
    QTest.mouseClick(gallery.tiles["bunny"], Qt.MouseButton.LeftButton)  # a real click lands
    assert cf.settings()["filter"] == "bunny"
    gallery.done(0)
    cf._SAVED.clear()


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


def test_the_window_comes_into_sight_with_its_cards_in(tmp_path, monkeypatch):
    # (user 2026-12-28, build 7: "the loading bug is back") a quick read of the store showed the empty shell first
    _app()
    from sprigcast import plugin_store
    from sprigcast.app import plugins_window
    from sprigcast.app.plugins_window import PluginsWindow

    monkeypatch.setattr(plugins_window, "REVEAL_MS", 60_000)  # (a loaded test machine: not the late way in, below)

    ids = [p.stem for p in sorted(plugin_store.STORE_DIR.glob("*.py")) if not p.stem.startswith("_")]
    w = PluginsWindow(_window(tmp_path, ids=ids))
    at_reveal = []
    real = w._reveal
    w._reveal = lambda: (at_reveal.append(len(_cards(w))), real())
    w.show()
    w._read_back(w._psp.read_store(tmp_path))  # the read back before the page is made
    assert w._shown_whole is False and "yours" not in w._built
    _wait(w, lambda: at_reveal)
    first = w._first_screen()
    assert first <= at_reveal[0] < len(ids)  # a screen of cards, and not all of them: that held the app
    _wait(w, lambda: not w._cards_waiting)
    names = [c.property("plugin") for c in _cards(w)]
    assert len(names) == len(set(names)) == len(w.added())
    assert w._cards[-1].property("more")  # Get More stays last
    spots = [w._grid.getItemPosition(w._grid.indexOf(c))[:2] for c in w._cards]
    assert spots == [divmod(i, w._columns) for i in range(len(spots))]
    w.done(0)


def test_a_slow_pc_makes_its_cards_a_screen_at_a_time_too(tmp_path):
    # shown by REVEAL_MS before the store was read: all 50 cards were then made in one go, which held the app
    _app()
    from sprigcast import plugin_store
    from sprigcast.app.plugins_window import PluginsWindow

    ids = [p.stem for p in sorted(plugin_store.STORE_DIR.glob("*.py")) if not p.stem.startswith("_")]
    w = PluginsWindow(_window(tmp_path, ids=ids))
    w._known = w._psp.read_store(tmp_path)
    w._reveal()
    w.show()
    _wait(w, lambda: w._cards)
    w._fill_yours()  # read again before the rest are in: still a screen first
    assert w._cards_waiting
    _wait(w, lambda: not w._cards_waiting)
    # (Dew, build 17 trial 2: saving a new plugin held the window 396 ms making them all again) a plugin added or
    # removed later, at the top: a screen now and the rest below it, out of sight
    w._fill_yours()
    assert w._cards_waiting
    _wait(w, lambda: not w._cards_waiting)
    w._scroll.verticalScrollBar().setValue(w._scroll.verticalScrollBar().maximum())
    if w._scroll.verticalScrollBar().value() > 0:  # scrolled down: all at once, so nothing in view jumps
        w._fill_yours()
        assert not w._cards_waiting
    w.done(0)


def test_a_search_finds_cards_still_to_come(tmp_path):
    _app()
    from sprigcast import plugin_store
    from sprigcast.app.plugins_window import PluginsWindow

    ids = [p.stem for p in sorted(plugin_store.STORE_DIR.glob("*.py")) if not p.stem.startswith("_")]
    w = PluginsWindow(_window(tmp_path, ids=ids))
    w.show()
    _wait(w, lambda: w._cards_waiting)
    last = sorted(w.added(), key=lambda p: p.name.lower())[-1]
    w.search.setText(last.name)
    assert not w._cards_waiting
    assert last.id in [c.property("plugin") for c in _cards(w) if not c.isHidden()]
    w.done(0)
