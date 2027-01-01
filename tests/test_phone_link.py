"""Phone + PC link on the PC (Petal pc-08/link): Your Phones' cards, the top bar's Away chip and phone mark, the Away
Mode pop-up, the Away / Back hotkey and Let This Phone In?'s Control From Anywhere."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch, caplog):
    import logging

    caplog.set_level(logging.INFO)
    from sprigcast import anywhere_alerts, away_mode, community

    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    away_mode.forget()
    if hasattr(anywhere_alerts, "forget"):
        anywhere_alerts.forget()
    yield
    away_mode.forget()


class _Link:
    def __init__(self, device):
        self.device, self.phones, self.state = device, [1], "ready"


def _links(devices=()):
    from PySide6.QtCore import QObject, Signal

    class Links(QObject):
        changed = Signal()

        def __init__(self):
            super().__init__()
            self.links = {d.id: _Link(d) for d in devices}
            self.calls = []

        def state(self, device_id):
            return "in use" if device_id in self.links else "off"

        def set_on(self, device_id, on):
            self.calls.append((device_id, on))

    return Links()


def _window(devices=(), linked=(), sources=()):
    from PySide6.QtWidgets import QWidget

    from sprigcast.control.pairing import Pairing
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    class Server:
        listening, port = True, 4455

    Server.pairing = Pairing(list(devices))
    Server.sessions = []
    Server.anywhere = _links(linked)
    win = QWidget()
    win.control = Server()
    win.collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                                     sources=list(sources),
                                     scenes=[Scene(id="b1", name="Gameplay", canvas="horizontal", kind="show"),
                                             Scene(id="b2", name="Be Right Back", canvas="horizontal", kind="show")])
    win.collection.hotkeys = {}
    return win


def _phone(i="d1", platform="android"):
    from sprigcast.control.pairing import Device

    device = Device(id=i, name="SprigCast Companion", key="k" + i, added="2026-12-20")
    device.platform = platform
    return device


def test_the_top_bar_shows_the_phone_linked_from_anywhere_and_the_away_chip_with_back(caplog):
    _app()
    from sprigcast import away_mode
    from sprigcast.app.phone_link import LinkMarks

    phone = _phone()
    win = _window([phone], [phone])
    marks = LinkMarks(win)
    marks.look()
    assert marks.linked() == ["Android Phone"]
    assert not marks.phone.isHidden() and marks.chip.isHidden()
    assert "Connected From Anywhere" in marks.phone.button.toolTip()
    assert any("1 phone linked from anywhere" in r.getMessage() for r in caplog.records)
    away_mode.load()["state"] = {"since": 0, "hidden": [], "muted": [], "guard": False, "bloom_before": ""}
    marks.look()
    assert not marks.chip.isHidden() and ":" in marks.minutes.text()
    win.control.anywhere.links.clear()
    away_mode.load()["state"] = None
    marks.look()
    assert marks.isHidden()


def test_the_phones_card_switches_control_from_anywhere_and_logs_it(caplog):
    _app()
    from sprigcast.app.phone_link import set_anywhere

    phone = _phone()
    win = _window([phone])
    assert set_anywhere(win, "d1", True, "Your Phones")
    assert win.control.anywhere.calls == [("d1", True)]
    assert any("Control From Anywhere switched on from Your Phones" in r.getMessage() for r in caplog.records)
    win.control.anywhere = None
    assert not set_anywhere(win, "d1", False)


def test_away_mode_settings_list_only_this_gardens_things_and_save_them():
    _app()
    from sprigcast import away_mode
    from sprigcast.app.away_settings import AwaySettings
    from sprigcast.app.hotkeys import AWAY_TOGGLE
    from sprigcast.core.scene import SourceConfig

    win = _window(sources=[SourceConfig(id="w", kind="camera", name="Webcam", settings={}),
                           SourceConfig(id="m", kind="audio_input", name="Mic", settings={}),
                           SourceConfig(id="m2", kind="audio_input", name="Desk Mic", settings={})])
    box = AwaySettings(win)
    assert list(box.hide_switches) == ["w"] and list(box.mute_switches) == ["Mic", "Desk Mic"]
    assert box.hide_switches["w"].isChecked()  # never set: every webcam hidden and the main mic muted
    assert box.mute_switches["Mic"].isChecked() and not box.mute_switches["Desk Mic"].isChecked()
    assert box.bloom_row.isHidden()
    box.show_other.setChecked(True)
    assert not box.bloom_row.isHidden()
    box.bloom_pick.setCurrentText("Be Right Back")
    box.guard.setChecked(False)
    from PySide6.QtGui import QKeySequence

    box.key_box.setKeySequence(QKeySequence("Ctrl+Shift+A"))
    for step in range(4):
        box.go(step)
        assert [not p.isHidden() for p in box.pages] == [n == step for n in range(4)]
    box._save()
    got = away_mode.settings()
    assert got["hide"] == [{"item": "Webcam"}] and got["mute"] == ["Mic"]
    assert got["guard"] is False and got["bloom"] == "Be Right Back"
    assert win.collection.hotkeys[AWAY_TOGGLE] == "Ctrl+Shift+A"


def test_the_away_back_hotkey_is_listed():
    from sprigcast.app import hotkeys
    from sprigcast.core.scene import Canvas, SceneCollection

    listed = dict(hotkeys.actions(SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])))
    assert listed[hotkeys.AWAY_TOGGLE] == "Away / Back"


def test_let_this_phone_in_switches_on_the_phone_the_service_names(caplog):
    _app()
    from sprigcast.app import phone_link

    win = _window([_phone("d1")])
    assert phone_link.let_in_anywhere(win, "d3")
    assert win.control.anywhere.calls == [("d3", True)]
    assert any("switched on from Let This Phone In?" in r.getMessage() for r in caplog.records)
    assert not phone_link.let_in_anywhere(win, "")  # an older service names no phone: left off, and said
    assert win.control.anywhere.calls == [("d3", True)]
    assert any("didn't name it" in r.getMessage() for r in caplog.records)
    assert "d3" not in caplog.text


def test_phone_alerts_has_a_switch_for_every_kind_the_link_sends():
    _app()
    from sprigcast import anywhere_alerts
    from sprigcast.app.phone_link import alerts_card

    from PySide6.QtWidgets import QWidget

    page = QWidget()
    page._fill_phones = lambda: None
    card = alerts_card(page)
    assert [row.kind for row in card.alert_rows] == list(anywhere_alerts.KINDS)


def test_the_away_chip_gives_way_on_the_tightest_header():
    _app()
    from sprigcast import away_mode
    from sprigcast.app.phone_link import LinkMarks

    win = _window()
    marks = LinkMarks(win)
    away_mode.load()["state"] = {"since": 0, "hidden": [], "muted": [], "guard": False, "bloom_before": ""}
    marks.look()
    marks.set_compact(1)
    assert marks.away_word.isHidden() and not marks.minutes.isHidden()
    marks.set_compact(2)  # the minutes move to the tooltip, so the account picture keeps its place
    assert marks.minutes.isHidden() and ":" in marks.chip.toolTip()
    marks.set_compact(0)
    assert not marks.away_word.isHidden() and not marks.minutes.isHidden()
    away_mode.load()["state"] = None
