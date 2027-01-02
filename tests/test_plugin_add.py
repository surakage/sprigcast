"""Adding plugin sources from + → Plugins (soak 2026-11-15)."""

import time
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    monkeypatch.setattr(keyring, "get_password", lambda *a: None)
    _app = QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastPluginAddTest")
    QSettings().clear()
    from sprigcast import plugin_store
    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal"), Scene(id="p", name="P", canvas="horizontal", kind="part")],
                          active_scenes={"horizontal": "a"})
    show = next(p for p in plugin_store.catalog() if p.id == "slide_show")
    plugin_store.install(tmp_path / "plugins", show)
    w = MainWindow(col, tmp_path / "scenes.json")
    w.selected_scene_id = "a"
    yield w, col
    w.close()
    plugin_store.remove(tmp_path / "plugins", "slide_show")


def test_a_slide_show_fills_the_canvas(window, monkeypatch):
    from sprigcast.app import main_window

    w, col = window

    class Accept:
        def __init__(self, _title, values, _defaults, _parent, cls=None, collection=None, grab=None):
            self._values = dict(values)

        def exec(self):
            return True

        def values(self):
            return self._values

    monkeypatch.setattr(main_window, "SettingsDialog", Accept)
    w._add_from_class("slideshow", "Slide show")
    config = next(s for s in col.sources if s.kind == "slideshow")
    item = next(i for s in col.scenes for i in s.items if i.source == config.id)
    assert (config.settings["width"], config.settings["height"]) == (1920, 1080)
    assert (item.x, item.y, item.scale) == (0, 0, 1)


def test_the_plugins_menu_is_not_rebuilt_while_it_opens(window):
    w, _col = window
    from PySide6.QtWidgets import QMenu

    w._plus = QMenu()
    w._fill_sprig_plus(w._plus)  # + beside Sprigs, with Plugins filled as it's made
    before = list(w.more_menu.actions())
    w.more_menu.aboutToShow.emit()
    assert w.more_menu.actions() == before  # same entries under the pointer: the first click lands
    assert any(a.text() == "Slide Show" for a in before)


def test_at_rest_the_show_lets_go_of_what_it_held(window, monkeypatch):
    """2-hour soak: an hour after stopping, the app sat at ~415 MB against ~200 MB fresh."""
    from sprigcast.core import pacing, painted

    w, _col = window
    trims = []
    monkeypatch.setattr(pacing, "trim_working_set_later", lambda done=None, compact=False: done(trims.append(1) or True))
    painted._ART[("x", 1, 1)] = object()
    w.recording = object()  # still recording: nothing is let go
    w._rest_if_idle()
    assert not trims and painted._ART
    w.recording = None
    swept = []
    monkeypatch.setattr(pacing, "settle", lambda: swept.append(1) or 0.0)
    w._rest_if_idle()
    assert trims == [1] and not painted._ART
    assert not swept  # on screen: the full look through Python's objects waits (191 ms, 22 late frames)
    w.showMinimized()
    w._sweep_if_due()
    assert swept == [1]
    w._sweep_if_due()
    assert swept == [1]  # once per rest


def test_stopping_several_outputs_rests_once(window, monkeypatch):
    """The soak's stop ran the at-rest clean-up three times in 0.4 s, once per output."""
    w, _col = window
    rests = []
    monkeypatch.setattr(w, "_rest_if_idle", lambda: rests.append(1))
    w.REST_AFTER_MS = 10
    for _ in range(3):  # recording, stream and clips stop together
        w._rest_soon()
    from PySide6.QtCore import QCoreApplication, QElapsedTimer

    clock = QElapsedTimer()
    clock.start()
    while clock.elapsed() < 200:
        QCoreApplication.processEvents()
    assert rests == [1]


def test_one_hitch_in_a_second_does_not_read_busy(window):
    from types import SimpleNamespace

    from sprigcast.app.health_word import HealthJudge

    w, _col = window
    w._late_before = 0
    w._judge = HealthJudge(settle_s=0)  # past the start-up seconds, where the drawing alone says nothing
    w._show_render_health(SimpleNamespace(fps=60, dropped_ticks=1, render_ms=3.0))
    assert "Smooth" in w.status.text()
    w._show_render_health(SimpleNamespace(fps=60, dropped_ticks=3, render_ms=3.0))
    assert "Busy" in w.status.text()


def test_started_minimized_the_window_is_drawn_once_first(window, caplog):
    import logging
    import time

    from PySide6.QtWidgets import QApplication

    window, _col = window
    with caplog.at_level(logging.INFO, logger="sprigcast.app.main_window"):
        window.show_minimized_drawn(settle_ms=50)
        assert window.isVisible() and window.windowOpacity() == 0.0  # shown see-through, so it gets drawn
        deadline = time.monotonic() + 3
        while "drawn once first" not in caplog.text and time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.01)
    assert "started minimized: drawn once first" in caplog.text
    assert window.windowOpacity() == 1.0


def test_a_plugin_installed_before_the_add_menu_opened_logs_no_error(window, caplog):
    """PC test 2026-11-16: every plugin install logged "no attribute 'more_menu'" (the + menu isn't built yet)."""
    w, _col = window
    if hasattr(w, "more_menu"):
        del w.more_menu
    w._fill_more_menu()  # what an install or update calls
    from PySide6.QtWidgets import QMenu

    w._plus = QMenu()
    w._fill_sprig_plus(w._plus)  # opening + beside Sprigs later builds the Plugins menu, filled
    assert any(a.text() == "Slide Show" for a in w.more_menu.actions())
    w._fill_more_menu()
    assert "more_menu" not in caplog.text


def test_a_plugin_needing_a_sign_in_is_gray_and_opens_stream_settings(window, monkeypatch):
    """(user 2026-12-06) grayed out in + → Plugins, checked as the menu opens; a click goes to the sign-in."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import main_window
    from sprigcast.app.menu_look import DIM, NOTE

    w, _col = window
    from PySide6.QtWidgets import QMenu

    w._plus = QMenu()
    w._fill_sprig_plus(w._plus)  # + beside Sprigs has Plugins
    need = {"slideshow": "Sign in to Twitch"}
    monkeypatch.setattr(main_window, "kind_needs_sign_in", lambda kind: need.get(kind, ""))
    w.more_menu.aboutToShow.emit()
    row = next(a for a in w.more_menu.actions() if a.text() == "Slide Show")
    assert row.property(DIM) and row.property(NOTE) == "Sign In" and row.toolTip() == "Sign in to Twitch"
    opened, added = [], []
    monkeypatch.setattr(w, "_open_settings", lambda tab="General", *a: opened.append(tab))
    monkeypatch.setattr(w, "_add_from_class", lambda *a, **k: added.append(a))
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    assert not row.isEnabled()
    w.more_menu.popup(QPoint(50, 50))
    QApplication.processEvents()
    QTest.mouseClick(w.more_menu, Qt.MouseButton.LeftButton, pos=w.more_menu.actionGeometry(row).center())
    for _ in range(3):
        QApplication.processEvents()
    assert opened == ["Stream"] and not added
    need.clear()  # signed in: the next opening lists it as usual
    w.more_menu.aboutToShow.emit()
    row = next(a for a in w.more_menu.actions() if a.text() == "Slide Show")
    assert not row.property(DIM) and row.isEnabled()


def test_plugins_are_added_like_sprigs_not_leaves(window, monkeypatch):
    """(user 2026-12-06) "plugins are added like sprigs and not leaves": + Add in Build has no Plugins; + beside
    Sprigs does, and a plugin picked there comes as a sprig of its own in the Plugins folder, in no bloom."""
    from PySide6.QtWidgets import QMenu

    from sprigcast.app import main_window
    from sprigcast.core.scene import PART_KIND

    w, col = window
    w.selected_scene_id = "p"
    w._fill_add_source_menu()
    assert "Plugins" not in [a.text() for a in w.add_source_menu.actions()]
    w._plus = QMenu()
    w._fill_sprig_plus(w._plus)
    assert "Plugin Sprig" in [a.text() for a in w._plus.actions()]

    class Accept:
        def __init__(self, _title, values, *_a, **_k):
            self._values = dict(values)

        def values(self):
            return self._values

    monkeypatch.setattr(main_window, "SettingsDialog", Accept)
    monkeypatch.setattr(main_window, "modal", lambda _d: True)
    placements = sum(1 for s in col.sources if s.kind == PART_KIND)
    w._add_from_class("slideshow", "Slide show", sprig=True)
    config = next(s for s in col.sources if s.kind == "slideshow")
    part = next(s for s in col.scenes if s.kind == "part" and any(i.source == config.id for i in s.items))
    folder = next(f for f in col.part_folders() if f.id == part.folder)
    assert folder.name == "Plugins"
    assert sum(1 for s in col.sources if s.kind == PART_KIND) == placements  # placed in no bloom


def test_a_loose_plugin_sprig_has_a_layout_on_each_canvas_and_no_placement():
    """own_sprig(canvases=...): the + beside Sprigs way, a layout per canvas, placed in no bloom."""
    from sprigcast.core.scene import PART_KIND, Canvas, Scene, SceneCollection, SourceConfig

    col = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080),
                                    Canvas(id="vertical", width=1080, height=1920)],
                          scenes=[Scene(id="a", name="A", canvas="horizontal")], active_scenes={"horizontal": "a"})
    col.sources.append(SourceConfig(id="clock-1", kind="text", name="Clock", settings={}))
    part = col.own_sprig(Scene(id="", name="", canvas="horizontal"), "clock-1", (400, 120), "Clock", "top_right",
                         canvases=["horizontal", "vertical"])
    assert {s.canvas for s in col.shapes(part)} == {"horizontal", "vertical"}
    assert all(s.items and s.items[0].source == "clock-1" for s in col.shapes(part))
    assert not any(s.kind == PART_KIND for s in col.sources)
    assert not col.scene("a").items


def test_the_look_after_a_garden_switch_says_how_long_ago_it_was(window, monkeypatch, caplog):
    """(Dew, build 16 PC log) "after the garden switch: looked through everything" came 16 min after the switch and
    read as if the switch had just happened: the line says how long after."""
    import logging

    from sprigcast.core import pacing

    w, _col = window
    w.recording = None
    monkeypatch.setattr(pacing, "trim_working_set_later", lambda done=None, compact=False: None)
    monkeypatch.setattr(pacing, "settle", lambda: 12.0)
    monkeypatch.setattr(pacing, "private_mb", lambda: 300.0)
    monkeypatch.setattr(w, "_in_use", lambda now=None: False)
    w._garden_left, w._garden_left_at = True, time.monotonic() - 16 * 60
    with caplog.at_level(logging.INFO, logger="sprigcast.app.main_window"):
        w._rest_if_idle()
    assert "at rest 16 min after a garden switch: looked through everything in 12 ms" in caplog.text


def test_an_apps_change_gets_its_undo_step_once_a_switch_settles(window, monkeypatch):
    """(Dew, build 17) An app's source.set in a switch to Main packed the whole garden for Undo at once and held the
    window 396 ms: the step is taken later, after the switch's quiet, and Undo still undoes it."""
    from sprigcast.core import pacing

    w, col = window
    w._remember_for_undo()
    before = col.to_text()
    packed = []
    real = w._packed
    monkeypatch.setattr(w, "_packed", lambda text: packed.append(1) or real(text))
    monkeypatch.setattr(pacing, "_quiet_until", time.monotonic() + 30)  # a bloom switch is settling
    col.scenes[0].name = "Changed by an app"
    w._changed(undo_later=True)
    assert not packed and w._undo_timer.isActive()  # nothing packed while the window is busy
    w._undo_when_settled()
    assert not packed and w._undo_timer.isActive()  # still quiet: it waits for the switch to settle
    w.undo()  # Undo first takes the waiting step, then undoes the app's change
    assert col.scenes[0].name == "A" and col.to_text() == before
