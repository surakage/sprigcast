"""Dew's Windows check of build 13: what each fix keeps."""

import types

from PySide6.QtWidgets import QApplication


def _pump(ms=60):
    from PySide6.QtTest import QTest

    QTest.qWait(ms)


def test_a_tall_plugin_pop_up_keeps_the_shared_top():
    """Acorn Toss is taller than the usual pop-up: it opened higher than Critter Catch, over the top bar."""
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store.acorn_toss import AcornTossSource
    from sprigcast.store.critter_catch import CritterCatchSource

    QApplication.instance() or QApplication([])
    seen = []
    for cls in (CritterCatchSource, AcornTossSource):
        d = SettingsDialog(cls.__name__, dict(cls.defaults), dict(cls.defaults), None, cls=cls)
        d.show()
        _pump(200)
        room = d.screen().availableGeometry()
        seen.append(d.y())
        assert d.geometry().bottom() <= room.bottom()
        d.close()
        d.deleteLater()
    assert len(set(seen)) == 1


def test_clips_pause_for_a_check_and_come_back():
    from sprigcast.app.main_window import MainWindow

    turned = []
    fake = types.SimpleNamespace(replay=object(), streaming=None, recording=None)

    def toggle(on):
        turned.append(on)
        fake.replay = object() if on else None

    fake._toggle_replay = toggle
    with MainWindow._clips_paused(fake):
        assert fake.replay is None
    assert turned == [False, True] and fake.replay is not None
    fake.replay, turned[:] = None, []
    with MainWindow._clips_paused(fake):
        pass
    assert turned == []  # Clips off: left off


def test_a_search_marks_the_card_it_found():
    from sprigcast.app.settings_cards import SetCard
    from sprigcast.app.settings_window import SettingsWindow
    from sprigcast.core.scene import Canvas, SceneCollection

    QApplication.instance() or QApplication([])
    s = SettingsWindow(SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)]),
                       default_recordings_folder="/tmp", encoder="x264")
    s.show()
    _pump(300)
    s.find("Ducking")
    _pump(100)
    lit = [c.title() for c in s.stack.currentWidget().findChildren(SetCard) if c.found]
    assert lit == ["Ducking"]
    s.close()
    s.deleteLater()


def test_the_speed_test_says_it_was_not_twitch(monkeypatch):
    from sprigcast.app import optimize

    monkeypatch.setattr(optimize, "upload_speed", lambda: 23_400)
    p = optimize.PcProfile(wants_stream=True)
    p.extra["collection"] = None
    assert optimize._measure_upload(p) == "23.4 Mbps (speed test)"
    assert p.extra["upload_source"] == "Cloudflare"
