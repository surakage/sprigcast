"""Tools → Video Requests (user 2026-12-08, mockup "Video Requests"): the list shown and changed from the window, the
plugin's rules and picked rewards kept on its leaf, and the Tools menu entry the plugin brings."""

import sys
from types import SimpleNamespace

import pytest

from sprigcast import community, plugin_hooks, plugin_store
from sprigcast.core import painted

pytest.importorskip("PySide6.QtWidgets")

ABOUT = {"ok": True, "title": "Lofi", "channel": "Beats", "seconds": 200, "live": False}


@pytest.fixture
def vr(tmp_path, monkeypatch):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastVideoRequestsTest")
    QSettings().clear()
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    monkeypatch.setattr(community, "GATE_ON", False)
    monkeypatch.setattr(community, "reward_choices",
                        lambda platform="twitch": [("", "None"), ("R", "Request a Video"), ("X", "Hydrate")])
    plugin = next(p for p in plugin_store.catalog() if p.id == "video_requests")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_video_requests"]
    if module._TIMER is not None:  # (a slow run let its half-second look switch the plugin off mid-test)
        module._TIMER.stop()
    module.QUEUE = module.Queue(tmp_path / "vr.json")
    module._SETTINGS.clear()
    module._SETTINGS.update({**module.VideoRequestsSource.defaults, "only_live": False})
    monkeypatch.setattr(module.REWARD, "settle", lambda ref, keep: None)
    monkeypatch.setattr(module.KICK_REWARD, "settle", lambda ref, keep: None)
    monkeypatch.setattr(module, "_reply", lambda platform, text, settings: None)
    monkeypatch.setattr(module, "look_up", lambda video: ABOUT)

    class Now:  # the helper thread's check, run at once
        def __init__(self, target, **_):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(module, "_check_thread", Now)
    yield module
    module._stop_page()
    plugin_store.remove(tmp_path / "plugins", "video_requests")


def run_later(module):
    with module._later_lock:
        jobs = list(module._later)
        module._later.clear()
    for job in jobs:
        job()


@pytest.fixture
def window(vr):
    from sprigcast.app.video_requests_window import VideoRequestsWindow

    source = SimpleNamespace(id="s1", kind="video_requests", settings={"reward_id": "R", "only_live": False})
    changed = []
    host = SimpleNamespace(collection=SimpleNamespace(sources=[source]), _settings_changed=changed.append)
    w = VideoRequestsWindow(None, host=host, run=lambda job, back: None, vr=vr)
    w.source, w.changed = source, changed
    yield w
    w._timer.stop()
    w.deleteLater()


def add(vr, *videos):
    for n, video in enumerate(videos):
        vr.request(video, f"V{n}", "twitch", str(n), f"r{n}")
        run_later(vr)


def test_the_list_and_the_one_playing(vr, window):
    assert window.now_title.text() == "Nothing Playing" and not window.skip.isEnabled()
    assert window.area.isHidden() and not window.empty.isHidden()
    add(vr, "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")
    vr.next_video()
    window.look()
    assert window.now_title.text() == "Lofi" and window.now_who.text() == "Requested by V0"
    assert window.skip.isEnabled() and window.play.mark == "pause"
    rows = window.rows.rows()
    assert [r.entry["video"] for r in rows] == ["bbbbbbbbbbb", "ccccccccccc"] and window.count.text() == "2 Waiting"
    window.pause_or_play()
    assert vr.current()["paused"] and window.play.mark == "play" and window.state.text() == "Paused"


def test_buttons_change_the_list(vr, window):
    add(vr, "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")
    window.look()
    ids = [r.entry["id"] for r in window.rows.rows()]
    window.move(ids[2], 0)
    assert [r.entry["video"] for r in window.rows.rows()] == ["ccccccccccc", "aaaaaaaaaaa", "bbbbbbbbbbb"]
    window.rows.rows()[1].remove.click()
    assert [e["video"] for e in vr.queue()] == ["ccccccccccc", "bbbbbbbbbbb"]
    window.rows.rows()[1].play_now.click()
    assert vr.current()["video"] == "bbbbbbbbbbb" and len(window.rows.rows()) == 1
    window.skip_one()
    assert vr.current()["video"] == "ccccccccccc" and not window.rows.rows()


def test_a_backup_playlist_song_says_so(vr, window):
    vr._start(vr.Entry(id="b1", video="aaaaaaaaaaa", title="Rain", platform="", by="", backup=True))
    window.look()
    assert window.now_who.text() == "From your Backup Playlist" and window.now_mark.isHidden()


def test_a_dropped_row_lands_where_it_was_let_go(vr, window):
    add(vr, "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc")
    window.look()
    window.show()
    window.rows.box.activate()
    rows = window.rows.rows()
    assert window.rows.index_at(rows[0].geometry().top() + 1) == 0
    assert window.rows.index_at(rows[2].geometry().bottom() + 2) == 3


def test_you_add_a_link(vr, window):
    window.link.setText("https://example.com/song")
    assert not window.add.isEnabled()
    window.link.setText("lofi beats")  # by link only
    assert not window.add.isEnabled()
    window.link.setText("https://youtu.be/aaaaaaaaaaa")
    assert window.add.isEnabled()
    window.add.click()
    run_later(vr)
    window.look()
    assert [e["video"] for e in vr.queue()] == ["aaaaaaaaaaa"] and window.link.text() == ""
    window.link.setText("https://youtu.be/aaaaaaaaaaa")
    window.add.click()  # already in the list: said at once
    assert window.tip.text() == "Not added: it's already in the list."


def test_over_its_own_settings_only_the_list_shows(vr):
    """Its rules changed here would be undone by the settings pop-up's Save, so they stay with the pop-up."""
    from sprigcast.app.video_requests_window import VideoRequestsWindow

    host = SimpleNamespace(collection=SimpleNamespace(sources=[]))
    w = VideoRequestsWindow(None, host=host, run=lambda job, back: None, vr=vr, rules=False)
    assert w.rules.isHidden() and not w.rows.isHidden()
    w._timer.stop()
    w.deleteLater()


def test_settings_go_on_the_leaf(window):
    assert not window.only_live.isChecked() and window.no_leaf_row.isHidden()
    assert window.rewards["reward_id"].currentData() == "R"
    window.longest.setValue(5)
    window.who_skips.group.button(0).click()
    window.rewards["kick_reward_id"].setCurrentIndex(2)
    assert window.source.settings["max_minutes"] == 5 and window.source.settings["mods_skip"] is False
    assert window.source.settings["kick_reward_id"] == "X"
    assert window.changed and window.changed[-1] == [window.source]


def test_without_its_leaf_the_rules_wait(vr):
    from sprigcast.app.video_requests_window import VideoRequestsWindow

    host = SimpleNamespace(collection=SimpleNamespace(sources=[]))
    w = VideoRequestsWindow(None, host=host, run=lambda job, back: None, vr=vr)
    assert not w.no_leaf_row.isHidden() and not w.longest.isEnabled()
    w._timer.stop()
    w.deleteLater()


def test_the_list_lives_with_its_item_not_in_tools(vr):
    """(user 2026-12-15) "why is video request under tools": it opens from the item's right-click and its settings."""
    from sprigcast.app import video_requests_window

    assert video_requests_window.plugin() is vr
    assert "Video Requests…" not in [label for label, _fn in plugin_hooks.tools()]
    assert vr.VideoRequestsSource.row_buttons["open_list"][:2] == ("Song and Video List", "Open")


def test_the_right_click_opens_the_window_through_the_real_api(vr, monkeypatch):
    """Tools > Video Requests... showed "That plugin hit a problem": the entry gave the card the window's control view
    (WindowHost), which isn't a widget, so Qt refused it. The item's right-click takes the same road now."""
    from PySide6.QtWidgets import QWidget

    from sprigcast.app import modal as modal_module
    from sprigcast.app.control_server import WindowHost
    from sprigcast.app.video_requests_window import VideoRequestsWindow

    window = QWidget()
    window.collection = SimpleNamespace(sources=[])
    window._settings_changed = lambda sources: None
    opened = []
    monkeypatch.setattr(modal_module, "modal", opened.append)
    entries = []
    source = SimpleNamespace(kind=vr.KIND)
    vr._menu(SimpleNamespace(host=WindowHost(window)), source, lambda label, fn: entries.append((label, fn)))
    assert entries[0][0] == "Open the List…"
    entries[0][1]()
    assert len(opened) == 1 and isinstance(opened[0], VideoRequestsWindow)
    assert opened[0].parent() is window and opened[0].host is window
    opened[0]._timer.stop()
    opened[0].deleteLater()
    window.deleteLater()


def test_no_sprig_yet_offers_add():
    """(Petal, build 18 B4) "Add Video Requests first (+ beside Sprigs › Plugins)" named a way and gave none."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.video_requests_window import KIND, VideoRequestsWindow

    QApplication.instance() or QApplication([])
    made = []

    class Host:
        collection = type("C", (), {"sources": []})()

        def _add_from_class(self, kind, name, sprig=False):
            made.append((kind, sprig))

    host = Host()
    w = VideoRequestsWindow(None, host=host)
    assert not w.no_leaf_row.isHidden() and w.add_leaf.text() == "+ Add"
    w.add_leaf.click()
    for _ in range(3):
        QApplication.processEvents()
    assert made == [(KIND, True)]
