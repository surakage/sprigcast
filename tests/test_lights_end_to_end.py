"""Lights driven as a streamer drives them (user 2026-12-22 "go over the lights entirely, check all the settings, make
sure they work"): two Key Lights and a color light, each a real web server on this computer with an Elgato's own
answers, changed by blooms on both canvases, viewers, hotkeys and apps."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from sprigcast import key_lights as kl
from sprigcast import light_viewers as lv
from sprigcast.light_kinds import base, elgato


class Lamp:
    """An Elgato light on 127.0.0.1. `miss`: how many calls to leave unanswered (a Wi-Fi hiccup)."""

    def __init__(self, serial: str, product: str = "Elgato Key Light"):
        self.state = {"on": 1, "brightness": 40, "temperature": 200}
        self.miss, self.miss_puts, self.calls = 0, 0, []
        lamp = self

        class Web(BaseHTTPRequestHandler):
            def _answer(self, body) -> None:
                out = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def _go(self) -> None:
                sent = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/elgato/accessory-info":
                    self._answer({"productName": product, "serialNumber": serial, "displayName": f"Light {serial}"})
                    return
                lamp.calls.append(self.command)
                if lamp.miss > 0:
                    lamp.miss -= 1
                    self.close_connection = True  # hangs up with no answer
                    return
                if sent and lamp.miss_puts > 0:
                    lamp.miss_puts -= 1
                    self.close_connection = True
                    return
                if sent:
                    new = json.loads(sent)["lights"][0]
                    for gone in ("hue", "saturation") if "temperature" in new else ("temperature",) if "hue" in new \
                            else ():
                        lamp.state.pop(gone, None)
                    lamp.state.update(new)
                self._answer({"numberOfLights": 1, "lights": [dict(lamp.state)]})

            do_GET = do_PUT = _go

            def log_message(self, *_args) -> None:
                pass

        self.web = ThreadingHTTPServer(("127.0.0.1", 0), Web)
        self.port = self.web.server_address[1]
        threading.Thread(target=self.web.serve_forever, args=(0.02,), daemon=True).start()

    @property
    def on(self) -> bool:
        return bool(self.state["on"])


class Garden:
    """A garden with both canvases: what's on air on each."""

    def __init__(self, wide="w1", tall="t1"):
        self.canvases = [SimpleNamespace(id="wide", enabled=True), SimpleNamespace(id="tall", enabled=True)]
        self.air = {"wide": wide, "tall": tall}

    def active_scene(self, canvas):
        return SimpleNamespace(id=self.air[canvas]) if self.air[canvas] else None


@pytest.fixture
def lamps(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841 (kept while the test runs: timers need it)
    monkeypatch.setattr(kl.community, "data_file", lambda name: tmp_path / name)
    monkeypatch.setattr(kl, "_STORE", None)
    monkeypatch.setattr(kl, "_REGISTERED", [False])
    monkeypatch.setattr(kl, "_API", [None])
    monkeypatch.setattr(kl, "RETRY_S", 0.01)
    monkeypatch.setattr(kl, "_find_again", lambda x, want: None)  # no real look around the network
    monkeypatch.setattr(base, "TIMEOUT_S", 1.0)
    for told in (kl._KNOWN, kl._SAID, kl._REACHABLE, kl._WANT, kl._MISSED, kl._READING):
        told.clear()
    kl._SEEN[0] = None
    lv._USED.clear()
    lv._BACK["at"] = None
    kl.GOING_BACK.clear()
    three = [Lamp("A"), Lamp("B"), Lamp("C", "Elgato Light Strip")]
    yield three
    if kl._TIMER is not None:
        kl._TIMER.stop()
    settle()
    for x in three:
        x.web.shutdown()
        x.web.server_close()
    from sprigcast.control import native

    native.unregister_actions(kl.__name__)


def settle() -> None:
    kl._JOBS.join()


def add(*lamps) -> list[str]:
    ids = [kl.add_light(elgato.info("127.0.0.1", x.port)).id for x in lamps]
    kl.read_all()
    settle()
    return ids


def stale() -> None:
    """The lights last answered a while ago."""
    for key, (state, _at) in list(kl._SAID.items()):
        kl._SAID[key] = (state, -1e9)


# Rules ---------------------------------------------------------------------------------------------------------------

def test_every_rule_reaches_every_light(lamps):
    a, b, strip = lamps
    ids = add(a, b, strip)
    kl.change(ids[0], brightness=70, kelvin=5000)
    kl.change(ids[2], color="#ff0000")
    settle()
    assert kl.set_rule("w1", kl.USE)
    kl.set_rule("w2", kl.OFF)
    kl.set_rule("w3", kl.ON)
    garden = Garden("w0", "t0")
    kl.follow(garden, False)
    look = {}
    for bloom in ("w2", "w3", "w2", "w1"):
        garden.air["wide"] = bloom
        kl.follow(garden, False)
        settle()
        look[bloom] = [x.on for x in lamps]
    assert look == {"w2": [False] * 3, "w3": [True] * 3, "w1": [True] * 3}
    assert a.state["brightness"] == 70 and a.state["temperature"] == 200
    assert strip.state["hue"] == 0 and strip.state["saturation"] == 100
    kl.set_rule(kl.LIVE, kl.OFF)
    kl.set_rule(kl.END, kl.ON)
    kl.follow(garden, True)
    settle()
    assert [x.on for x in lamps] == [False] * 3
    kl.follow(garden, False)
    settle()
    assert [x.on for x in lamps] == [True] * 3


def test_a_vertical_blooms_rule_works_beside_a_horizontal_one(lamps):
    a, b, _strip = lamps
    add(a, b)
    kl.set_rule("w1", kl.ON)
    kl.set_rule("t2", kl.OFF)
    garden = Garden("w1", "t1")
    kl.follow(garden, False)
    garden.air["tall"] = "t2"  # w1 stays on air on the horizontal canvas, with its own rule
    kl.follow(garden, False)
    settle()
    assert not a.on and not b.on


def test_a_bloom_that_stays_on_air_does_not_use_its_rule_again(lamps):
    a, *_ = lamps
    ids = add(a)
    kl.set_rule("w1", kl.ON)
    kl.set_rule("t1", kl.OFF)
    garden = Garden("w1", "t1")
    kl.follow(garden, False)
    garden.air["wide"] = "w0"  # only the horizontal bloom changed, to one with no rule
    kl.follow(garden, False)
    settle()
    assert a.on, "the vertical bloom's rule ran though that bloom didn't change"
    assert kl.known(ids[0]).on


def test_linked_blooms_that_change_together_use_one_rule(lamps):
    a, *_ = lamps
    add(a)
    kl.set_rule("w2", kl.OFF)
    kl.set_rule("t2", kl.ON)
    garden = Garden()
    kl.follow(garden, False)
    garden.air = {"wide": "w2", "tall": "t2"}
    kl.follow(garden, False)
    settle()
    assert not a.on  # the horizontal one's
    assert a.calls.count("PUT") == 1


def test_a_rule_set_on_the_bloom_on_air_shows_at_once(lamps, monkeypatch):
    from PySide6.QtWidgets import QMenu, QWidget

    from sprigcast.app.lights_window import fill_bloom_menu

    a, *_ = lamps
    add(a)
    monkeypatch.setattr(kl, "_API", [SimpleNamespace(collection=Garden("w1", "t1"))])
    for bloom, still_on in (("w9", True), ("t1", False)):
        menu = QMenu()
        fill_bloom_menu(menu, bloom, QWidget())
        next(x for x in menu.actions() if x.text() == "Turn Lights Off").trigger()
        settle()
        assert a.on is still_on, bloom


def test_the_rules_tab_sets_any_blooms_rule(lamps, monkeypatch):
    from sprigcast.app.lights_window import LightsWindow

    a, *_ = lamps
    add(a)
    garden = Garden("w1", "t1")
    names = {"wide": [("w1", "Gaming"), ("w2", "Chatting")], "tall": [("t1", "Ending Soon (Vertical)")]}
    garden.scenes_for = lambda canvas: [SimpleNamespace(id=i, name=n) for i, n in names[canvas]]
    monkeypatch.setattr(kl, "_API", [SimpleNamespace(collection=garden)])
    kl.set_rule("w2", kl.OFF)
    win = LightsWindow()

    def shown() -> list[str]:
        return [win.bloom_box.itemText(i) for i in range(win.bloom_box.count())]

    assert shown() == ["Gaming (Wide)", "● Chatting (Wide)", "Ending Soon (Vertical) (Tall)"]
    assert win.bloom_box.currentData() == "w2" and win.bloom_do.currentData() == kl.OFF
    win.bloom_box.setCurrentIndex(2)
    win.bloom_box.activated.emit(2)
    assert win.bloom_do.currentData() == ""
    i = win.bloom_do.findData(kl.OFF)
    win.bloom_do.setCurrentIndex(i)
    win.bloom_do.activated.emit(i)
    settle()
    assert kl.rule("t1") == kl.OFF and not a.on  # it's on air: at once
    assert shown()[2].startswith("●") and win.bloom_box.currentData() == "t1"
    win.deleteLater()


def test_blooms_of_the_same_name_say_their_canvas(monkeypatch):
    """(Dew, 0.7 build 3) "Test Bloom" twice in the Rules list, and no telling which was which."""
    on = SimpleNamespace(id="vertical", enabled=True)
    garden = SimpleNamespace(canvases=[SimpleNamespace(id="horizontal", enabled=True), on], scenes_for=lambda canvas: [
        SimpleNamespace(id=canvas[0], name="Test Bloom"), SimpleNamespace(id=canvas[0] + "2", name=f"Ending ({canvas})")])
    monkeypatch.setattr(kl, "_API", [SimpleNamespace(collection=garden)])
    assert kl.blooms() == [("h", "Test Bloom (Horizontal)"), ("h2", "Ending (horizontal)"),
                           ("v", "Test Bloom (Vertical)"), ("v2", "Ending (vertical)")]
    on.enabled = False
    assert [name for _key, name in kl.blooms()] == ["Test Bloom", "Ending (horizontal)"]


def test_the_open_window_follows_control_center(lamps, monkeypatch):
    """(Dew, 0.7 build 3) a change made outside SprigCast showed only after closing and opening the window."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import lights_window as lw

    monkeypatch.setattr(lw, "LOOK_MS", 60)
    a, b, _strip = lamps
    ids = add(a, b)
    win = lw.LightsWindow()

    def pump(seconds=0.4) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.005)

    win.show()
    pump(0.2)
    row = win.rows[ids[0]]
    a.state.update(on=0, brightness=83)
    pump()
    assert row.brightness.value() == 83 and not row.switch.isChecked()
    row.brightness.setSliderDown(True)  # being dragged: nothing moves it
    a.state.update(brightness=20)
    pump()
    assert row.brightness.value() == 83
    row.brightness.setSliderDown(False)
    pump()
    assert row.brightness.value() == 20
    b.miss = 10 ** 6  # a light that's off at the wall
    pump()
    asked = len(b.calls)
    pump(0.5)
    assert len(b.calls) - asked <= 2 * kl.TRIES
    win.show_page("rules")
    pump(0.2)
    asked = len(a.calls)
    pump(0.3)
    assert len(a.calls) == asked  # only while the lights show
    win.show_page("lights")
    win.hide()
    pump(0.2)
    asked = len(a.calls)
    pump(0.3)
    assert len(a.calls) == asked
    win.deleteLater()


# The network -----------------------------------------------------------------------------------------------------------

def test_a_missed_answer_is_asked_again(lamps):
    """(Dew's logs, 2026-12-21) a light missed one call as the stream started, so its rule never reached it."""
    a, b, _strip = lamps
    ids = add(a, b)
    kl.set_rule(kl.LIVE, kl.OFF)
    a.miss = 2
    kl.apply_rule(kl.LIVE)
    settle()
    assert not a.on and not b.on
    assert kl.reachable(ids[0])


def test_a_light_that_never_answers_is_shown_as_it_last_was(lamps):
    a, b, _strip = lamps
    ids = add(a, b)
    a.miss = 99
    kl.change(ids[0], on=False)
    settle()
    assert kl.reachable(ids[0]) is False and kl.known(ids[0]).on  # still on: the change never arrived
    assert len(a.calls) <= 1 + kl.TRIES + 1


def test_turning_on_keeps_what_control_center_set(lamps):
    a, *_ = lamps
    ids = add(a)
    stale()
    a.state.update(on=0, brightness=88, temperature=299)  # someone used Control Center since
    kl.change(ids[0], on=True)
    settle()
    assert a.state == {"on": 1, "brightness": 88, "temperature": 299}


def test_a_light_never_heard_from_keeps_its_own_settings(lamps):
    a, *_ = lamps
    who = kl.add_light(elgato.info("127.0.0.1", a.port))
    a.state.update(on=0, brightness=88, temperature=299)
    kl.change(who.id, on=True)
    settle()
    assert a.state == {"on": 1, "brightness": 88, "temperature": 299}


def test_steps_and_toggle_go_from_how_the_light_really_is(lamps):
    a, *_ = lamps
    ids = add(a)
    stale()
    a.state.update(on=0, brightness=80)
    kl.run_hotkey(f"light:{ids[0]}:toggle")
    settle()
    assert a.on
    stale()
    a.state.update(brightness=60)
    kl.run_hotkey(f"light:{ids[0]}:brighter")
    kl.run_hotkey(f"light:{ids[0]}:brighter")
    settle()
    assert a.state["brightness"] == 80


def test_a_toggle_asked_twice_still_toggles_once(lamps):
    a, *_ = lamps
    ids = add(a)
    stale()
    a.state.update(on=0)  # off since, in Control Center
    a.miss_puts = 1
    kl.run_hotkey(f"light:{ids[0]}:toggle")
    settle()
    assert a.on


def test_a_lights_new_address_is_found_by_itself(lamps, monkeypatch):
    a, *_ = lamps
    who = kl.add_light(kl.Light("elgato:A", "Key Light", "127.0.0.1", 9))  # nothing answers there any more
    now = elgato.info("127.0.0.1", a.port)
    looked = []
    monkeypatch.undo()
    monkeypatch.setattr(kl, "_STORE", kl.Store([who]))
    monkeypatch.setattr(kl, "save", lambda: None)
    monkeypatch.setattr(kl, "RETRY_S", 0.01)
    monkeypatch.setattr(kl, "_LOOKED", {})
    monkeypatch.setattr(elgato, "find", lambda _s=2.5: (looked.append(1), ([now], []))[1])
    kl.change(who.id, on=False)
    for _ in range(200):
        if not a.on:
            break
        time.sleep(0.02)
    assert not a.on and who.port == a.port
    who.port = 9
    kl.change(who.id, on=True)
    settle()
    time.sleep(0.1)
    assert looked == [1]  # an unplugged light isn't looked for again and again


def test_a_system_proxy_never_gets_the_lights_calls(lamps, monkeypatch):
    a, *_ = lamps
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert elgato.info("127.0.0.1", a.port) is not None


# Only while it's used ----------------------------------------------------------------------------------------------------

def test_the_look_runs_only_while_something_needs_it(lamps):
    a, *_ = lamps

    def running() -> bool:
        return kl._TIMER is not None and kl._TIMER.isActive()

    ids = add(a)
    assert not running()
    lv.set_settings(on=True)
    assert running()
    kl.remove_light(ids[0])
    assert not running()  # no lights: nothing runs
    add(a)
    assert running()  # viewers were still on, so chat works again
    lv.set_settings(on=False)
    assert not running()


# Viewers -----------------------------------------------------------------------------------------------------------------

def test_go_back_covers_every_light_and_ends_with_the_feature(lamps):
    a, _b, strip = lamps
    add(a, strip)
    s = lv.set_settings(on=True, back_s=30, only_live=False)
    lv.ask("red", "x", now=100.0, s=s)  # the color light only
    lv.ask("warm", "y", now=110.0, s=s)  # both
    settle()
    assert a.state["temperature"] == 344
    lv.set_settings(on=False)  # turned off while waiting: back now, not never
    settle()
    assert a.state["temperature"] == 200 and strip.state.get("temperature") == 200 and "hue" not in strip.state


def test_go_back_does_not_undo_a_rule(lamps):
    a, *_ = lamps
    add(a)
    kl.set_rule(kl.END, kl.OFF)
    s = lv.set_settings(on=True, back_s=30)
    lv.ask("warm", "x", now=100.0, s=s)
    kl.apply_rule(kl.END)  # the stream ended before the time was up
    lv.go_back(now=200.0)
    settle()
    assert not a.on


def test_go_back_keeps_what_the_streamer_changed_meanwhile(lamps):
    a, *_ = lamps
    ids = add(a)
    s = lv.set_settings(on=True, back_s=30, only_live=False)
    lv.ask("warm", "x", now=100.0, s=s)
    kl.run_hotkey(f"light:{ids[0]}:off")
    settle()
    lv.go_back(now=200.0)
    settle()
    assert not a.on and a.state["temperature"] == 200  # still off, and no longer the viewer's white


def test_replies_fit_white_lights_and_do_not_flood(lamps):
    a, _b, strip = lamps
    add(a)
    s = lv.set_settings(on=True, only_live=False, cooldown_s=10)

    def line(text, user):
        return SimpleNamespace(text=text, user=user, user_id=user, badges=(), platform="twitch")

    first = lv.heard_line(line("!light banana", "x"), s, True, 100.0)
    assert "red" not in first and "warm" in first  # Key Lights are white only
    assert lv.heard_line(line("!light banana", "y"), s, True, 101.0) is None  # one answer, not one per try
    assert lv.heard_line(line("!light", "z"), s, True, 102.0) is None
    assert "warm" in lv.heard_line(line("!light warm", "z"), s, True, 103.0)  # a real change still answers
    how = lv.heard_line(line("!light", "z"), s, True, 120.0)
    assert "red" not in how and "!light warm" in how
    add(strip)
    assert "red" in lv.heard_line(line("!light", "z"), s, True, 140.0)


# Hotkeys and apps -----------------------------------------------------------------------------------------------------------

def test_all_lights_hotkeys_do_every_job(lamps):
    a, b, _strip = lamps
    add(a, b)
    ids = [x for x, _label in kl.hotkey_actions()]
    assert [x for x in ids if x.startswith("light:*:")] == [f"light:*:{what}" for what, _ in kl.HOTKEY_JOBS]
    kl.run_hotkey("light:*:brighter")
    kl.run_hotkey("light:*:warmer")
    settle()
    assert [x.state["brightness"] for x in (a, b)] == [50, 50]
    assert all(x.state["temperature"] > 200 for x in (a, b))
