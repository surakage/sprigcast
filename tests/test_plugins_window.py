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


def test_your_plugins_are_cards_and_get_more_opens_the_store(tmp_path, monkeypatch):
    _app()
    from sprigcast.app import plugins_window
    from sprigcast.app.plugins_window import PluginsWindow

    monkeypatch.setattr(plugins_window, "plugin_kind", lambda _id: None)  # (whatever a test before this loaded)

    w = PluginsWindow(_window(tmp_path))
    w.show()
    _wait(w, lambda: _cards(w))
    assert w.current_page() == "yours" and not w._side.isVisible()
    assert [c.property("plugin") for c in _cards(w)] == ["fan_crown"]
    card = _cards(w)[0]
    assert card.switch is None  # (not loaded here: nothing to switch or add)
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
    assert card.state.full == "On in Gameplay"
    card.switch.setChecked(False)
    assert not win.collection.scenes[0].items[0].visible and card.state.full == "Off"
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


def test_a_cards_words_lead_to_its_sprig_or_say_it_is_in_no_bloom(tmp_path):
    """(Dew, build 18) some cards had a switch, some only Add, and "On · Not in a Bloom" didn't say if it works."""
    _app()
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app.plugins_window import PluginsWindow
    from sprigcast.core.scene import PART_KIND, Scene, SceneItem, SourceConfig

    win = _window(tmp_path, placed=True)
    col = win.collection
    bloom = col.scenes[0]
    leaf = bloom.items.pop()  # its own sprig, in no bloom yet
    col.scenes.append(Scene(id="p1", name="Fan Crown", canvas="horizontal", kind="part", items=[leaf]))
    gone, put = [], []
    win.show_leaf_in_build = lambda *where: gone.append(where)

    def place(part, where):
        put.append((part, where))
        col.sources.append(SourceConfig(id="ps", kind=PART_KIND, name="Fan Crown", settings={"scene": "p1"}))
        bloom.items.append(SceneItem(source="ps"))

    win._add_part_source = place
    win._add_plugin_to_bloom = lambda *_a: (_ for _ in ()).throw(AssertionError("a second one"))
    w = PluginsWindow(win)
    w.show()
    _wait(w, lambda: _cards(w))
    card = _cards(w)[0]
    assert card.state.full == "On, Not in a Bloom" and card.switch.isChecked()
    card.findChild(QPushButton, "pluginAdd").click()  # that sprig goes in, not a second one
    card = _cards(w)[0]
    assert put == [("p1", "b1")] and card.state.full == "On in Gameplay"
    assert card.findChild(QPushButton, "pluginAdd") is None
    bloom.items[-1].visible = False  # its sprig's eye shut in the bloom: on, and nobody sees it
    w._refresh_card(next(p for p in w.added() if p.id == "fan_crown"))
    card = _cards(w)[0]
    assert card.state.full == "On, Hidden in Gameplay"
    card.state._go()
    _wait(w, lambda: gone)
    assert gone == [("fc", "b1")]


def test_critter_faces_switch_says_its_camera_and_takes_the_filter_off(tmp_path, monkeypatch):
    _app()
    from sprigcast.app.plugins_window import PluginsWindow, tool_class
    from sprigcast.core.scene import SourceConfig

    win = _window(tmp_path, ids=("critter_faces",))
    from sprigcast.plugins import load_plugins

    win.plugin_report = load_plugins(tmp_path)
    tool = tool_class("critter_faces")
    import sys

    faces = sys.modules[tool.__module__]
    monkeypatch.setattr(faces, "_file", lambda: tmp_path / "faces.json")
    faces._SAVED.clear()
    w = PluginsWindow(win)
    w.show()
    _wait(w, lambda: _cards(w))
    assert _cards(w)[0].state.full == "On, No Camera"
    win.collection.sources.append(SourceConfig(id="cam", kind="camera", name="Cam"))
    plugin = next(p for p in w.added() if p.id == "critter_faces")
    w._refresh_card(plugin)
    card = _cards(w)[0]
    assert card.state.full == "On Cam"
    assert faces.put_on(["cam"]) == ["cam"]
    card.switch.setChecked(False)
    assert card.state.full == "Off" and not faces.WEARERS and faces.put_on(["cam"]) == []
    assert faces.extension_view({**faces.settings(), "extension": True}) is None
    faces.change("filter", "fox")  # a filter picked in the gallery turns it on
    assert faces.settings()["on"] and "cam" in faces.WEARERS
    faces.put_on([])
    w.done(0)


def test_a_plugin_not_added_yet_has_its_switch_off_and_an_add(tmp_path):
    _app()
    from PySide6.QtWidgets import QPushButton

    from sprigcast.app.plugins_window import PluginsWindow

    win = _window(tmp_path, placed=True)
    win.collection.scenes[0].items.clear()
    win.collection.sources.clear()
    asked = []
    win._add_plugin_to_bloom = lambda *a: asked.append(a)  # its pop-up, cancelled
    w = PluginsWindow(win)
    w.show()
    _wait(w, lambda: _cards(w))
    card = _cards(w)[0]
    assert card.state.full == "Not in a Bloom" and not card.switch.isChecked()
    assert card.findChild(QPushButton, "pluginAdd") is not None
    card.switch.setChecked(True)
    _wait(w, lambda: asked)
    assert len(asked) == 1 and asked[0][2] == "b1" and not card.switch.isChecked()
    w.done(0)


def test_a_cards_link_opens_build_on_its_bloom_with_its_sprig_picked(tmp_path, monkeypatch):
    from sprigcast.core.scene import PART_KIND, Scene, SceneItem, SourceConfig
    from test_build_easy import _window as main_window

    col, w = main_window(tmp_path, monkeypatch, "card-link")
    col.sources += [SourceConfig(id="leaf", kind="color", name="Crown", settings={"color": "#ff0000"}),
                    SourceConfig(id="ps", kind=PART_KIND, name="Crown", settings={"scene": "sp"})]
    col.scenes += [Scene(id="sp", name="Crown", canvas="horizontal", kind="part", items=[SceneItem(source="leaf")]),
                   Scene(id="h2", name="Gaming", canvas="horizontal",
                         items=[SceneItem(source="bg"), SceneItem(source="ps"), SceneItem(source="mic")])]
    w._set_mode("live")
    w.show_leaf_in_build("leaf", "h2")
    assert w.mode == "build" and w.selected_scene_id == "h2" and w._item().source == "ps"
    w.close()
