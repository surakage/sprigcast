"""(user 2026-12-22) Right-click > Preview plays a plugin's own moments on the canvas, and an open pop-up's choices
show there before Save. The Preview card and Simulate button are gone from plugin settings."""

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _put_away(tmp_path_factory):
    """The store plugins loaded here leave with the file: other tests expect none added."""
    had = {n for n in sys.modules if n.startswith("sprigcast_plugin_")}
    yield
    from sprigcast import plugin_store

    for name in [n for n in sys.modules if n.startswith("sprigcast_plugin_") and n not in had]:
        plugin_store.remove(tmp_path_factory.getbasetemp(), name.removeprefix("sprigcast_plugin_"))


class Leaf:
    """The engine's leaf, awake or not."""

    kind, status, idle = "alerts", "ok", False

    def __init__(self, asleep=False):
        self.asleep, self.played = asleep, []

    def simulate(self, simulation):
        self.played.append(simulation)
        return True


@pytest.fixture
def window(tmp_path, monkeypatch):
    import keyring
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    from sprigcast.plugins import load_plugin_file
    from pathlib import Path

    QApplication.instance() or QApplication([])
    store = Path(__file__).parents[1] / "src" / "sprigcast" / "store"
    for name in ("alerts", "ad_break"):
        load_plugin_file(store / f"{name}.py")
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: None)
    QCoreApplication.setOrganizationName("SprigCastTests")
    QCoreApplication.setApplicationName("preview-menu")
    QSettings().clear()
    from sprigcast.app.main_window import MainWindow

    collection = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="al", kind="alerts", name="Alerts", settings={}),
                 SourceConfig(id="ad", kind="ad_break", name="Ad Break", settings={}),
                 SourceConfig(id="al-leaf", kind="scene", name="Alerts", settings={"scene": "al-sprig"}),
                 SourceConfig(id="both-leaf", kind="scene", name="Both", settings={"scene": "both"})],
        scenes=[Scene(id="b1", name="Bloom", canvas="horizontal", items=[SceneItem(source="al-leaf")]),
                Scene(id="al-sprig", name="Alerts", canvas="horizontal", kind="part", items=[SceneItem(source="al")]),
                Scene(id="both", name="Both", canvas="horizontal", kind="part",
                      items=[SceneItem(source="al-leaf"), SceneItem(source="ad")])],
        active_scenes={"horizontal": "b1"})
    win = MainWindow(collection, tmp_path / "scenes.json")
    yield win
    win.close()
    win.deleteLater()


def _preview(window, leaves):
    from sprigcast.app.menu_look import V1Menu

    menu = V1Menu("", window)
    window._add_plugin_previews(menu, leaves)
    return menu


def test_a_sprig_offers_its_plugins_own_previews(window):
    menu = _preview(window, window._plugin_leaves("al-leaf", "horizontal"))
    sub = menu.actions()[0].menu()
    assert menu.actions()[0].text() == "Preview"
    places = {a.text(): a.menu() for a in sub.actions()}
    assert list(places)[:1] == ["Twitch"] and "Raid" in [a.text() for a in places["Twitch"].actions()]
    both = _preview(window, window._plugin_leaves("both-leaf", "horizontal")).actions()[0].menu()
    named = {a.text(): a.menu() for a in both.actions()}
    assert set(named) == {"Alerts", "Ad Break"}
    assert [a.text() for a in named["Ad Break"].actions()] == ["Ads Coming Soon", "Ads Playing", "Last Seconds"]


def test_never_while_live_or_recording(window):
    window.recording = object()
    try:
        assert not _preview(window, window._plugin_leaves("al", "horizontal")).actions()[0].isEnabled()
        assert not window.preview_plugin("al", "twitch:raid")
    finally:
        window.recording = None


def test_a_pick_plays_the_leaf_itself_with_its_sound(window, monkeypatch):
    leaf = Leaf()
    monkeypatch.setattr(window.engine, "_sources", {"al": leaf})
    monkeypatch.setattr(window, "_build_drawn_sources", lambda: {"al"})
    assert window.preview_plugin("al", "twitch:raid")
    assert leaf.played == ["twitch:raid"]
    assert window.engine.previewing == "al"  # heard, whichever bloom is on air
    assert window.collection.source("al").settings["shown_alert"] == "twitch:raid"  # and Build stays on it
    window._preview_over = 0
    window._end_preview()
    assert window.engine.previewing is None


def test_one_not_on_the_canvas_opens_its_sprig_and_plays_there(window, monkeypatch):
    leaf, drawn = Leaf(asleep=True), set()
    monkeypatch.setattr(window.engine, "_sources", {"ad": leaf})
    monkeypatch.setattr(window, "_build_drawn_sources", lambda: drawn)
    window.preview_plugin("ad", "moment:playing")
    assert not leaf.played and window.selected_scene_id == "both"
    leaf.asleep = False
    drawn.add("ad")
    import time

    window._play_preview("ad", "moment:playing", time.monotonic() + 1)
    assert leaf.played == ["moment:playing"]


def test_alerts_are_heard_by_the_streamer_until_monitor_is_picked():
    from sprigcast.app.main_window import hear_plugins

    collection = SceneCollection(canvases=[], sources=[SourceConfig(id="a", kind="alerts", name="A", settings={}),
                                          SourceConfig(id="b", kind="alerts", name="B", settings={"monitor": False}),
                                          SourceConfig(id="c", kind="ad_break", name="C", settings={})])
    from sprigcast.plugins import load_plugin_file
    from pathlib import Path

    load_plugin_file(Path(__file__).parents[1] / "src" / "sprigcast" / "store" / "alerts.py")
    hear_plugins(collection)
    assert [s.settings.get("monitor") for s in collection.sources] == [True, False, None]


def test_an_open_pop_ups_choices_show_on_the_canvas_and_cancel_puts_them_back(window, monkeypatch):
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app.source_preview import CanvasDraft
    from sprigcast.core.source import source_class

    sent = []
    monkeypatch.setattr(window, "_send_whole", lambda *_a: sent.append(window._draft_leaf))
    config = window.collection.source("al")
    dialog = SettingsDialog("Alerts", source_class("alerts").defaults, config.settings, window, cls=source_class("alerts"))
    draft = CanvasDraft(window, config, dialog)
    monkeypatch.setattr(dialog, "isVisible", lambda: True)
    draft.look()
    draft.look()
    assert not sent  # nothing changed: nothing sent
    monkeypatch.setattr(dialog, "canvas_choices", lambda: {"show_for": 12})
    draft.look()
    assert not sent  # it waits for the choice to stand still
    draft.look()
    assert sent[-1].id == "al" and sent[-1].settings["show_for"] == 12
    assert "show_for" not in config.settings  # never in the garden itself before Save
    draft.stop(saved=False)
    assert sent[-1] is None and window._draft_leaf is None
    dialog.deleteLater()


def test_alerts_previews_on_the_right_too(window):
    """(Petal's plugins10) Alerts has the same pop-up as every plugin now, so its sample plays beside it."""
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.core.source import source_class

    assert isinstance(window._form_grab(source_class("alerts"), "alerts"), SampleGrab)


def test_a_stepped_plugin_previews_on_the_right(window):
    """(user 12-27 "preview on the right ... make sure the preview actually works") its sample, nothing started."""
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.core.source import known_kinds, source_class

    kind = next((k for k in known_kinds() if getattr(source_class(k), "__module__", "").endswith("hydration")), None)
    if kind is None:
        return
    assert isinstance(window._form_grab(source_class(kind), kind), SampleGrab)


def test_a_plugin_with_one_card_keeps_its_settings():
    """Snap's one card went missing once its pop-up had no Preview beside it."""
    from pathlib import Path

    from PySide6.QtWidgets import QApplication

    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.core.source import source_class
    from sprigcast.plugins import load_plugin_file

    QApplication.instance() or QApplication([])
    load_plugin_file(Path(__file__).parents[1] / "src" / "sprigcast" / "store" / "snap.py")
    cls = source_class("snap")
    dialog = SettingsDialog("Snap", dict(cls.defaults), {}, None, cls=cls)
    dialog.show()
    try:
        assert dialog.fields["flash"].isVisible()  # (12-27) Quick Start; the rest folded under More
        rest = [frame for frame in dialog.step_cards.values() if "freeze_screen" in frame.step_keys]
        assert rest and {"freeze_screen", "save_polaroid_copy"} <= set(rest[0].step_keys)
        for key in ("freeze_screen", "save_polaroid_copy"):
            assert dialog.rows[key].isVisibleTo(dialog.rows[key].parentWidget()), key
    finally:
        dialog.hide()
        dialog.deleteLater()
