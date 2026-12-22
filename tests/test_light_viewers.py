"""Viewers change the lights' color (user 2026-12-20): !light in chat and a reward they type into, with waits,
who may use it, white-only lights, refunds, Go Back After, and the Control API's lights.color."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from sprigcast import key_lights as kl
from sprigcast import light_viewers as lv
from sprigcast.light_kinds.base import Light, State


@pytest.fixture
def lights(monkeypatch, tmp_path):
    monkeypatch.setattr(kl.community, "data_file", lambda name: tmp_path / name)
    monkeypatch.setattr(kl, "_STORE", None)
    monkeypatch.setattr(kl, "_REGISTERED", [False])
    for told in (kl._KNOWN, kl._SAID, kl._REACHABLE, kl._WANT, kl._MISSED, kl._READING):
        told.clear()
    sent = []
    monkeypatch.setattr(kl, "_queue", lambda job: sent.append(job))  # nothing goes to the network
    monkeypatch.setattr(kl, "_restart_follow", lambda: None)
    replies = []
    monkeypatch.setattr(lv, "_reply", lambda platform, text, s: replies.append((platform, text)))
    lv._USED.clear()
    lv._BACK["at"] = None
    kl.GOING_BACK.clear()
    for x in (Light("elgato:a", "Key Light", "h", 9123),
              Light("lifx:b", "Strip", "h", 56700, "lifx", 2500, 9000, {"mac": "00"})):
        kl.store().lights.append(x)
        kl._KNOWN[x.id] = State(True, 40, 4800)
    yield replies
    from sprigcast.control import native

    native.unregister_actions(kl.__name__)


def _line(text, user="moplet", badges=(), platform="twitch"):
    return SimpleNamespace(text=text, user=user, user_id=user, badges=badges, platform=platform, notice=False,
                           ignored="")


def test_off_until_turned_on(lights):
    assert not lv.wanted() and lv.chat_words() == {}
    lv.set_settings(on=True)
    assert lv.wanted() and lv.chat_words() == {"light": "Lights"}


def test_a_color_goes_to_color_lights_and_a_white_to_all(lights):
    s = lv.set_settings(on=True)
    ok, reply = lv.ask("purple", "Moplet", s=s)
    assert ok and "purple" in reply
    assert kl._KNOWN["lifx:b"].color == "#8000ff" and kl._KNOWN["elgato:a"].color == ""
    ok, _ = lv.ask("warm", "Moplet", s=s)
    assert ok and kl._KNOWN["elgato:a"].kelvin == 2900 and kl._KNOWN["lifx:b"].color == ""
    assert kl._KNOWN["lifx:b"].brightness == 40  # brightness stays the streamer's


def test_white_only_lights_and_unknown_words_say_so(lights):
    s = lv.set_settings(on=True, lights=["elgato:a"])
    ok, reply = lv.ask("red", "Moplet", s=s)
    assert not ok and "white only" in reply
    ok, reply = lv.ask("banana", "Moplet", s=s)
    assert not ok and "warm, cool or 4000K" in reply and "red" not in reply  # nothing a white light can't show
    ok, reply = lv.ask("banana", "Moplet", s=lv.set_settings(lights=[]))
    assert not ok and "don't know" in reply
    s = lv.set_settings(only_live=True)
    ok, reply = lv.ask("warm", "Moplet", live=False, s=s)
    assert not ok and "stream" in reply


def test_chat_command_waits_who_and_places(lights):
    s = lv.set_settings(on=True, cooldown_s=10, viewer_cooldown_s=60, places=["twitch"])
    assert lv.heard_line(_line("!light blue"), s, True, 100.0).startswith("moplet changed")
    assert lv.heard_line(_line("!light red", user="sap"), s, True, 105.0) is None  # everyone waits 10 s
    assert lv.heard_line(_line("!light red", user="sap"), s, True, 111.0) is not None
    assert lv.heard_line(_line("!light green"), s, True, 130.0) is None  # the same viewer waits 60 s
    assert lv.heard_line(_line("!light green", badges=("moderator",)), s, True, 131.0) is not None  # mods don't
    assert lv.heard_line(_line("!light green", platform="kick"), s, True, 300.0) is None  # not on Kick
    assert "!light red" in lv.heard_line(_line("!light"), s, True, 400.0)  # how to use it
    s = lv.set_settings(who="subscribers")
    assert lv.heard_line(_line("!light pink", user="new"), s, True, 500.0) is None
    assert lv.heard_line(_line("!light pink", user="sub", badges=("subscriber",)), s, True, 500.0) is not None
    assert lv.heard_line(_line("hello"), s, True, 600.0) is None


def test_reward_refunds_a_word_that_isnt_a_color(lights, monkeypatch):
    lv.set_settings(on=True, only_live=False)
    settled = []
    monkeypatch.setattr(lv.REWARD, "id", "r1")
    monkeypatch.setattr(lv.REWARD, "settle", lambda ref, keep: settled.append((ref, keep)))
    monkeypatch.setattr(lv.community, "GATE_ON", False)
    event = SimpleNamespace(kind="redeem", platform="twitch", reward_id="r1", text="teal", user="Moplet",
                            user_id="1", ref="x1", test=False)
    assert lv.heard(event) == "changed" and settled[-1] == ("x1", True)
    event.text, event.ref = "my mom", "x2"
    assert lv.heard(event) == "refunded" and settled[-1] == ("x2", False)
    assert "points are back" in lights[-1][1]
    event.reward_id = "other"
    assert lv.heard(event) is None


def test_go_back_after(lights):
    s = lv.set_settings(on=True, back_s=30)
    lv.ask("red", "a", now=100.0, s=s)
    lv.ask("blue", "b", now=110.0, s=s)  # the time restarts; the look before the first change is kept
    assert not lv.go_back(now=130.0)
    assert lv.go_back(now=141.0)
    assert kl._KNOWN["lifx:b"].color == "" and kl._KNOWN["lifx:b"].kelvin == 4800


def test_control_api_color(lights):
    from sprigcast.control.native import ApiError

    kl._sync()
    answer = kl._api_color_set(None, {"color": "orange"})
    assert kl._KNOWN["lifx:b"].color == "#ff8000" and answer["states"][1]["color"] == "#ff8000"
    with pytest.raises(ApiError):
        kl._api_color_set(None, {"light": "Key Light", "color": "red"})  # white only
    kl._api_color_set(None, {"light": "Key Light", "color": "cool"})
    assert kl._KNOWN["elgato:a"].kelvin == 6500
    kl._api_set(None, {"light": "Strip", "color": "white"})
    assert kl._KNOWN["lifx:b"].color == ""
    with pytest.raises(ApiError):
        kl._api_set(None, {"color": "banana"})


def test_rule_keeps_a_color(lights):
    kl._KNOWN["lifx:b"] = State(True, 40, 4800, "#ff0000")
    assert kl.set_rule("bloom1", kl.USE)
    back = kl.from_json(kl.to_json(kl.store()))
    assert back.rules["bloom1"]["looks"]["lifx:b"].color == "#ff0000"


def test_window_viewers_page(lights):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.lights_window import LightsWindow

    lv.set_settings(on=True)
    w = LightsWindow()
    w.show_page("viewers")
    assert w.viewers_frame.isVisibleTo(w) and not w.lights_frame.isVisibleTo(w)
    assert w.viewers.on.isChecked() and len(w.viewers.which_pills) == 2
    assert "Key Light" in w.viewers.white_note.text()
    assert "elgato:a" in w.rows and not w.rows["elgato:a"].swatches and w.rows["lifx:b"].swatches
    w.viewers.wait_all.setValue(25)
    assert lv.settings()["cooldown_s"] == 25
    w.deleteLater()
