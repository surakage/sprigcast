"""Tools > Lights (0.7): Wi-Fi lights (Elgato first, then Hue, LIFX, Govee, Nanoleaf, WiZ, Yeelight) on/off,
brightness and temperature, found on the home network, bloom rules."""

from __future__ import annotations

import io
import json
import socket
import struct
import time
from types import SimpleNamespace

import pytest

from sprigcast import key_lights as kl
from sprigcast.light_kinds import base, elgato


class FakeLight:
    """One Key Light's web control: remembers what it was told, answers like the real one."""

    def __init__(self):
        self.state = {"on": 0, "brightness": 20, "temperature": 213}
        self.calls = []

    def __call__(self, request, timeout=None):
        self.calls.append((request.get_method(), request.full_url, request.data))
        if request.full_url.endswith("/elgato/accessory-info"):
            body = {"productName": "Key Light MK.2", "serialNumber": "CW99K1A05837", "displayName": "",
                    "macAddress": "3C:6A:9D:21:58:37"}
        else:
            if request.data:
                self.state.update(json.loads(request.data)["lights"][0])
            body = {"numberOfLights": 1, "lights": [dict(self.state)]}
        return io.BytesIO(json.dumps(body).encode())


@pytest.fixture
def fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(kl.community, "data_file", lambda name: tmp_path / name)
    monkeypatch.setattr(kl, "_STORE", None)
    monkeypatch.setattr(kl, "_REGISTERED", [False])
    monkeypatch.setattr(kl, "RETRY_S", 0.01)
    monkeypatch.setattr(kl, "_find_again", lambda x, want: None)  # no real look around the network
    for told in (kl._KNOWN, kl._SAID, kl._REACHABLE, kl._WANT, kl._MISSED, kl._READING):
        told.clear()
    kl._SEEN[0] = None
    fake = FakeLight()
    monkeypatch.setattr(base, "http_open", fake)
    yield fake
    from sprigcast.control import native

    native.unregister_actions(kl.__name__)


def _settle():
    for _ in range(200):
        if kl._JOBS.empty() and not kl._WANT:
            time.sleep(0.02)
            return
        time.sleep(0.01)


def test_kelvin_and_mireds_match_control_center():
    assert elgato.kelvin_to_mireds(7000) == 143
    assert elgato.kelvin_to_mireds(2900) == 344
    assert elgato.mireds_to_kelvin(213) == 4700
    assert elgato.kelvin_to_mireds(99999) == 143 and elgato.kelvin_to_mireds(10) == 344
    x = kl.Light("elgato:1", "K", "h", 9123, "elgato", 2900, 7000)
    assert kl.fit(x, kl.State(True, 0, 99999)) == kl.State(True, 3, 7000)


def test_nothing_shows_or_runs_until_a_light_is_added(fresh):
    assert not kl.has_lights()
    assert kl.hotkey_actions() == []
    kl.start(SimpleNamespace(collection=None))
    assert kl._TIMER is None or not kl._TIMER.isActive()
    from sprigcast.control import native

    assert "lights.set" not in native._PLUGIN_ACTIONS
    assert fresh.calls == []  # not one question to the network


def test_info_names_it_as_control_center_does(fresh):
    who = elgato.info("192.168.1.40")
    assert who.id == "elgato:CW99K1A05837"
    assert who.name == "Elgato Key Light MK.2 5837"
    assert who.host == "192.168.1.40" and who.port == 9123


def test_add_change_and_api(fresh):
    who = kl.add_light(elgato.info("192.168.1.40"))
    assert kl.has_lights()
    from sprigcast.control import native

    assert "lights.set" in native._PLUGIN_ACTIONS  # only now
    kl.read(who.id)
    _settle()
    assert kl.known(who.id) == kl.State(False, 20, 4700)
    kl.change(who.id, on=True)
    kl.change(who.id, brightness=55)
    kl.change(who.id, kelvin=3200)
    _settle()
    assert fresh.state == {"on": 1, "brightness": 55, "temperature": elgato.kelvin_to_mireds(3200)}
    puts = [c for c in fresh.calls if c[0] == "PUT"]
    assert 1 <= len(puts) <= 3  # a dragged slider sends only its newest value
    native._PLUGIN_ACTIONS["lights.set"].run(None, {"on": False})
    _settle()
    assert fresh.state["on"] == 0
    listed = native._PLUGIN_ACTIONS["lights.list"].run(None, {})
    assert listed["lights"][0]["name"] == "Elgato Key Light MK.2 5837"
    kl.remove_light(who.id)
    assert "lights.set" not in native._PLUGIN_ACTIONS and kl.hotkey_actions() == []


def test_saved_and_read_back(fresh, tmp_path, monkeypatch):
    who = kl.add_light(kl.Light("A1", "Key Light E920", "10.0.0.5"))
    kl._KNOWN[who.id] = kl.State(True, 40, 5000)
    assert kl.set_rule("bloom-1", kl.USE)
    assert kl.set_rule(kl.END, kl.OFF)
    monkeypatch.setattr(kl, "_STORE", None)
    again = kl.store()
    assert again.lights[0].name == "Key Light E920"
    assert again.rules["bloom-1"]["looks"]["A1"] == kl.State(True, 40, 5000)
    assert kl.rule(kl.END) == kl.OFF and kl.rule("other") is None


def test_use_as_now_needs_an_answer(fresh):
    kl.add_light(kl.Light("A1", "Key Light", "10.0.0.5"))
    assert kl.set_rule("bloom-1", kl.USE) is False
    assert kl.rule("bloom-1") is None


def test_hotkeys(fresh, monkeypatch):
    kl.add_light(kl.Light("A1", "Left", "10.0.0.5"))
    kl.add_light(kl.Light("B2", "Right", "10.0.0.6"))
    ids = [a for a, _ in kl.hotkey_actions()]
    assert "light:*:toggle" in ids and "light:A1:brighter" in ids and "light:B2:warmer" in ids
    kl._KNOWN["A1"] = kl.State(True, 50, 5000)
    kl._KNOWN["B2"] = kl.State(False, 50, 5000)
    sent = []
    monkeypatch.setattr(kl, "change", lambda lid, **f: sent.append((lid, f)))
    assert kl.run_hotkey("light:*:toggle")
    assert sent == [("A1", {"on": True}), ("B2", {"on": True})]
    assert not kl.run_hotkey("light:nope:on")
    assert not kl.run_hotkey("scene:x")


class _Col:
    def __init__(self):
        self.canvases = [SimpleNamespace(id="horizontal", enabled=True)]
        self.on = "a"

    def active_scene(self, _canvas):
        return SimpleNamespace(id=self.on)


def test_follow_blooms_and_live(fresh, monkeypatch):
    kl.add_light(kl.Light("A1", "Key Light", "10.0.0.5"))
    kl._KNOWN["A1"] = kl.State(True, 70, 4000)
    kl.set_rule("a", kl.USE)
    kl.set_rule("brb", kl.OFF)
    kl.set_rule(kl.LIVE, kl.USE, {"A1": kl.State(True, 90, 5600)})
    used = []
    monkeypatch.setattr(kl, "apply_rule", lambda key: used.append(key) or True)
    col = _Col()
    kl.follow(col, False)
    assert used == []  # SprigCast just opened: lights left as they are
    col.on = "brb"
    kl.follow(col, False)
    kl.follow(col, False)  # a quiet second does nothing
    col.on = "nothing-set"
    kl.follow(col, False)  # a bloom with no rule: leaves the lights alone
    col.on = "a"
    kl.follow(col, True)
    kl.follow(col, False)
    assert used == ["brb", kl.LIVE, "a", kl.END]


def test_apply_rule_off_turns_every_light_off(fresh, monkeypatch):
    kl.add_light(kl.Light("A1", "L", "10.0.0.5"))
    kl.add_light(kl.Light("B2", "R", "10.0.0.6"))
    kl.set_rule("brb", kl.OFF)
    sent = []
    monkeypatch.setattr(kl, "change", lambda lid, **f: sent.append((lid, f)))
    assert kl.apply_rule("brb")
    assert sorted(sent) == [("A1", {"on": False}), ("B2", {"on": False})]
    assert not kl.apply_rule("not-set")


def _answer(instance: str, host: str, address: str, port: int = 9123) -> bytes:
    from sprigcast.app.phone_mdns import PTR, SRV, A, name_bytes, record

    records = [record(elgato.SERVICE, PTR, name_bytes(instance), flush=False),
               record(instance, SRV, struct.pack("!HHH", 0, 0, port) + name_bytes(host)),
               record(host, A, socket.inet_aton(address))]
    return struct.pack("!HHHHHH", 0, 0x8400, 0, len(records), 0, 0) + b"".join(records)


def test_mdns_answers_give_each_lights_address():
    one = _answer("Elgato Key Light MK.2 5837._elg._tcp.local", "elgato-key-light-mk2-5837.local", "192.168.1.41")
    two = _answer("Elgato Key Light E920._elg._tcp.local", "elgato-key-light-e920.local", "192.168.1.42")
    found = base.mdns_found(elgato.SERVICE, [(one, "192.168.1.41"), (two, "192.168.1.42"), (one, "192.168.1.41")],
                            9123)
    assert found == [("192.168.1.41", 9123, "Elgato Key Light MK.2 5837"), ("192.168.1.42", 9123,
                                                                          "Elgato Key Light E920")]
    assert base.mdns_found(elgato.SERVICE, [(base.mdns_query(elgato.SERVICE), "192.168.1.9")], 9123) == []
    assert base.mdns_found(elgato.SERVICE, [(b"junk", "1.2.3.4")], 9123) == []


def _app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _pump(app, seconds=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def test_window_shows_rules_only_once_a_light_is_added(fresh):
    app = _app()
    from sprigcast.app.lights_window import LightsWindow

    win = LightsWindow()
    win.show()
    _pump(app, 0.1)
    assert win.empty.isVisible() and win.add_frame.isVisible()
    assert not win.tabs.isVisible() and not win.rules_frame.isVisible()  # nothing but Add until a light is added
    win.address.setText("192.168.1.40")
    win._add_address()
    _pump(app, 0.6)
    assert list(win.rows) == ["elgato:CW99K1A05837"]
    assert win.tabs.isVisible() and win.lights_frame.isVisible() and not win.add_frame.isVisible()
    assert not win.empty.isVisible()
    # (user 2026-12-21 on the PC: tabs, Kelvin numbers and Done cut off) the card is as wide as its widest line
    assert win._card.width() >= win._scroll.widget().minimumSizeHint().width()
    win.show_page("rules")
    assert win.rules_frame.isVisible() and not win.lights_frame.isVisible()
    row = win.rows["elgato:CW99K1A05837"]
    assert row.switch.isEnabled() and row.kelvin_text.value() == 4700
    row.brightness.setValue(80)
    _settle()
    assert fresh.state["brightness"] == 80
    win.rule_boxes[kl.LIVE].setCurrentIndex(win.rule_boxes[kl.LIVE].findData(kl.OFF))
    win._rule_picked(kl.LIVE, win.rule_boxes[kl.LIVE])
    assert kl.rule(kl.LIVE) == kl.OFF
    win.close()
    win.deleteLater()


def test_bloom_menu(fresh):
    _app()
    from PySide6.QtWidgets import QMenu, QWidget

    from sprigcast.app.lights_window import fill_bloom_menu

    kl.add_light(kl.Light("A1", "L", "10.0.0.5"))
    menu = QMenu()
    fill_bloom_menu(menu, "b1", QWidget())
    texts = [a.text() for a in menu.actions() if a.text()]
    assert texts[:4] == ["As They Are Now", "Lights On", "Lights Off", "Leave Alone"]  # the rules' own words (Dew, build 14; F7 build 18)
    assert not menu.actions()[0].isEnabled()  # no light has answered yet
    assert menu.actions()[3].isChecked()
    menu.actions()[2].trigger()
    assert kl.rule("b1") == kl.OFF
    menu.actions()[1].trigger()  # (user 2026-12-21) "option to turn lights off but not for on"
    assert kl.rule("b1") == kl.ON


def test_on_rule_turns_every_light_on_as_it_was_set(fresh):
    kl.add_light(kl.Light("A1", "L", "10.0.0.5"))
    assert kl.set_rule("b2", kl.ON)
    seen = []
    kl.change, real = (lambda lid, **f: seen.append((lid, f))), kl.change
    try:
        assert kl.apply_rule("b2")
    finally:
        kl.change = real
    assert seen == [("A1", {"on": True})]
    kl.remove_light("A1")


def test_menus_in_the_lights_window_have_their_own_background(fresh):
    """(user 2026-12-21) the ... menu beside a light was see-through."""
    app = _app()
    from sprigcast.app import theme
    from sprigcast.app.lights_window import LightsWindow

    theme.apply_theme(app)
    kl.add_light(kl.Light("A1", "L", "10.0.0.5"))
    win = LightsWindow()
    win.show()
    _pump(app, 0.1)
    row = win.rows["A1"]
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMenu

    colors = []

    def look():
        menu = next(m for m in QApplication_menus() if m.isVisible())
        img = menu.grab().toImage()
        colors.append(img.pixelColor(img.width() // 2, img.height() // 2).alpha())
        menu.close()

    def QApplication_menus():
        from PySide6.QtWidgets import QApplication

        return [w for w in QApplication.topLevelWidgets() if isinstance(w, QMenu)]

    QTimer.singleShot(150, look)
    from PySide6.QtWidgets import QPushButton

    row._more(next(b for b in row.findChildren(QPushButton) if b.text() == "⋯"))
    assert colors and colors[0] == 255
    win.close()
    win.deleteLater()


def _in_garden(monkeypatch, garden: str) -> None:
    shelf = SimpleNamespace(garden=lambda: SimpleNamespace(id=garden))
    monkeypatch.setattr(kl, "_API", [SimpleNamespace(gardens=SimpleNamespace(shelf=shelf))])


def test_a_blooms_rule_stays_in_its_own_garden(fresh, monkeypatch):
    """(Dew, 0.7 build 2) bloom ids repeat from garden to garden: Main's rule fired in Test Garden."""
    kl.add_light(kl.Light("A1", "L", "10.0.0.5"))
    _in_garden(monkeypatch, "main")
    kl.set_rule(kl.bloom_key("scene-10"), kl.OFF)
    assert kl.bloom_key("scene-10") == "main/scene-10" and kl.rule("main/scene-10") == kl.OFF
    col = _Col()
    col.on = "scene-10"
    assert kl.on_air(col) == {"horizontal": "main/scene-10"}
    _in_garden(monkeypatch, "test")
    assert kl.rule(kl.on_air(col)["horizontal"]) is None  # the same id in another garden: lights left alone
    kl.forget_bloom("scene-10")  # removed in Test Garden: Main's rule stays
    assert kl.rule("main/scene-10") == kl.OFF


def test_rules_from_before_move_to_the_open_garden_once(fresh, monkeypatch):
    kl.add_light(kl.Light("A1", "L", "10.0.0.5"))
    kl.set_rule("scene-10", kl.OFF)  # saved by 0.7 builds 1-2: no garden
    kl.set_rule(kl.LIVE, kl.ON)
    kl._adopt_old_rules("main")
    assert kl.rule("main/scene-10") == kl.OFF and kl.rule("scene-10") is None
    assert kl.rule(kl.LIVE) == kl.ON  # going live and stream end belong to every garden
    kl._adopt_old_rules("test")
    assert kl.rule("test/scene-10") is None


def test_bloom_menu_sets_this_gardens_rule(fresh, monkeypatch):
    _app()
    from PySide6.QtWidgets import QMenu, QWidget

    from sprigcast.app.lights_window import fill_bloom_menu

    kl.add_light(kl.Light("A1", "L", "10.0.0.5"))
    _in_garden(monkeypatch, "main")
    menu = QMenu()
    fill_bloom_menu(menu, "b1", QWidget())
    menu.actions()[2].trigger()
    assert kl.rule("main/b1") == kl.OFF and kl.rule("b1") is None


def test_a_light_that_times_out_is_not_reachable_and_the_next_still_changes(fresh, monkeypatch):
    """(Dew, PC logs 2026-12-21, 5 times) a light that timed out ended the worker thread: it stayed shown as
    answering, and the other light's change waited in the queue with nobody to send it."""
    crashes = []
    monkeypatch.setattr(kl.threading, "excepthook", lambda args: crashes.append(args.exc_type.__name__))
    kl.add_light(kl.Light("A1", "Slow", "10.0.0.5"))
    kl.add_light(kl.Light("B2", "Fine", "10.0.0.6"))
    _settle()
    sent = []

    def answer(x, *state):
        if x.id == "A1":
            raise TimeoutError("timed out")
        sent.append((x.id, *state))
        return state[0] if state else kl.State()

    monkeypatch.setattr(kl, "kind_of", lambda _x: SimpleNamespace(read=answer, write=answer, MIN_BRIGHTNESS=3))
    kl.read("A1")  # as at start-up
    _settle()
    assert crashes == [] and kl.reachable("A1") is False
    kl.set_rule(kl.LIVE, kl.OFF)
    kl.apply_rule(kl.LIVE)
    _settle()
    assert crashes == [] and kl.reachable("A1") is False
    assert [(i, st[0].on) for i, *st in sent if st] == [("B2", False)]


def test_a_light_past_its_own_range_shows_the_sliders_number(fresh, caplog):
    """(Dew, build 18, F7) a light said 8300 K; the box showed it, past what the light can do."""
    app = _app()
    from sprigcast.app.lights_window import LightsWindow

    win = LightsWindow()
    win.show()
    _pump(app, 0.1)
    win.address.setText("192.168.1.40")
    win._add_address()
    _pump(app, 0.6)
    row = win.rows["elgato:CW99K1A05837"]
    top = row.kelvin.maximum()
    import logging

    with caplog.at_level(logging.INFO, logger="sprigcast.app.lights_window"):
        from unittest import mock

        with mock.patch.object(kl, "known", lambda _id: kl.State(on=True, brightness=50, kelvin=top + 1300)):
            row.show_state()
    assert row.kelvin_text.value() == top
    assert "outside its" in caplog.text
    win.close()
    win.deleteLater()
