"""Dew's Windows check of build 12: what each fix keeps."""


from PySide6.QtCore import QSettings, QSize
from PySide6.QtWidgets import QApplication, QWidget


def _pump(ms=60):
    from PySide6.QtTest import QTest

    QTest.qWait(ms)


def test_guest_link_page_makes_no_link_by_itself(monkeypatch):
    from sprigcast.app import co_stream_card, guest

    app = QApplication.instance() or QApplication([])
    made = []
    room = dict(room="abcdefghijklmnop", key="k" * 32, guest_url="https://guest.slothbloom.com/g/abc",
                host_url="https://guest.slothbloom.com/h#x")
    monkeypatch.setattr(guest, "state", lambda s: {"state": "waiting", "words": "Waiting"})
    win = QWidget()
    win._guest_session = None
    win.start_guest_link = lambda: made.append(1) or guest.Session(**room, ask=True)
    card = co_stream_card.guest_card(win, start=False)
    assert made == [] and card.session is None
    assert co_stream_card.guest_card(win, start=False) is card and made == []
    assert not card.again.isHidden() and card.status.isHidden() and card.dot.isHidden()
    card.again.click()
    _pump()
    assert made == [1] and not card.status.isHidden()
    card.close()
    win.deleteLater()
    app.processEvents()


def test_garden_check_opens_at_the_size_it_had():
    from sprigcast.app import garden_check as gc

    QApplication.instance() or QApplication([])
    QSettings().remove(gc.SIZE_KEY)
    checks = [(f"Check {n}", True, "") for n in range(9)]
    snap = gc.GardenSnapshot(rows=[(f"Place {n}", "Horizontal", "good", "Good") for n in range(9)], checks=checks)
    try:
        for turn in range(2):
            pop = gc.garden_check_popup(lambda: snap, [], None)
            pop.show()
            first = pop.size()
            _pump(400)
            if turn:
                assert first == pop.size()
            assert QSettings().value(gc.SIZE_KEY) == pop.size()
            pop.close()
    finally:
        QSettings().remove(gc.SIZE_KEY)
    assert gc.USUAL == QSize(760, 640)


def test_optimize_is_wide_before_the_results(monkeypatch):
    from sprigcast.app import optimize
    from sprigcast.app.wizard import OptimizeWizard
    from sprigcast.core.scene import Canvas, SceneCollection
    from PySide6.QtCore import Qt

    QApplication.instance() or QApplication([])
    check = optimize.Check("upload", "Upload speed", lambda p: "12 Mbps",
                           describe=lambda p: "Upload speed (a short hidden test stream to Twitch: viewers never see it)")
    monkeypatch.setattr(optimize, "CHECKS", [check])
    w = OptimizeWizard(SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)]),
                       run_in_thread=False)
    seen = []
    run = w._run_check
    monkeypatch.setattr(w, "_run_check", lambda c: (
        seen.append((w.width(), w.check_list.item(0).data(Qt.ItemDataRole.UserRole))), run(c)))
    w.start_checks()
    assert seen == [(w.width(), ("Upload speed", "A short hidden test stream to Twitch: viewers never see it", False))]
    w.close()


def test_plugin_pop_ups_share_one_top():
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.store.emote_wall import EmoteWallSource
    from sprigcast.store.goal_tracker import GoalTrackerSource

    QApplication.instance() or QApplication([])
    tops = set()
    for cls in (EmoteWallSource, GoalTrackerSource):
        d = SettingsDialog(cls.__name__, dict(cls.defaults), dict(cls.defaults), None, cls=cls)
        d.show()
        _pump()
        tops.add((d.y(), d.height() > d.screen().availableGeometry().height() * .92))
        d.close()
        d.deleteLater()
    assert len({y for y, tall in tops if not tall}) <= 1


def test_brand_kits_lights_come_in_parts():
    from sprigcast.app.brand_kit_window import BrandKitWindow

    QApplication.instance() or QApplication([])
    w = BrandKitWindow(None)
    w.show()
    _pump()
    w.open_page("lights")
    assert w._lights_made is None  # the pane first, its parts a tick apart
    _pump(400)
    assert w._lights_made is not None and not w._light_steps
    w.close()

def test_guest_link_card_is_wide_enough_once_its_link_comes(monkeypatch):
    from sprigcast.app import co_stream_card, guest

    app = QApplication.instance() or QApplication([])
    room = dict(room="abcdefghijklmnop", key="k" * 32, guest_url="https://guest.slothbloom.com/g/abc",
                host_url="https://guest.slothbloom.com/h#x")
    monkeypatch.setattr(guest, "state", lambda s: {"state": "waiting", "words": "Waiting"})
    win = QWidget()
    win._guest_session = None
    wait = []
    win.start_guest_link_soon = wait.append
    win.start_guest_link = lambda: None
    card = co_stream_card.guest_card(win)
    card._card.setFixedWidth(330)  # (wide enough with no link: Windows' wider font, 444 px of buttons in 416)
    card.show()
    _pump()
    wait[0](guest.Session(**room, ask=True))
    _pump()
    scroll = card._scroll
    assert scroll.widget().width() <= scroll.viewport().width() + 1
    card.close()
    win.deleteLater()
    app.processEvents()
