"""Away mode (away_mode.py): Away changes only what's set, and Back undoes only what Away changed."""

import pytest

from sprigcast import away_mode, community
from sprigcast.control.native import ApiError


class FakeApi:
    def __init__(self):
        self.items = {"Facecam": True, "Alerts": True, "Old Cam": False}
        self.sounds = {"Mic": False, "Desk Mic": True, "Music": False}
        self.paused = False
        self.on_air = "Main"
        self.events = []

    def plugin_event(self, name, data):
        self.events.append((name, data))

    def run(self, name, data):
        if name == "item.status":
            if data["item"] not in self.items:
                raise ApiError("not_found", "no")
            return {"visible": self.items[data["item"]]}
        if name in ("item.hide", "item.show"):
            self.items[data["item"]] = name == "item.show"
            return {"visible": self.items[data["item"]]}
        if name == "sounds.list":
            return {"sounds": [{"name": n, "muted": m} for n, m in self.sounds.items()]}
        if name == "sound.mute":
            self.sounds[data["sound"]] = data["muted"]
            return {}
        if name == "break.get":
            return {"paused": self.paused}
        if name == "break.pause":
            self.paused = data["on"]
            return {}
        if name == "bloom.current":
            return {"onAir": {"horizontal": {"name": self.on_air}, "vertical": None}}
        if name == "bloom.show":
            self.on_air = data["bloom"]
            return {}
        raise AssertionError(name)


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    away_mode.forget()
    yield tmp_path
    away_mode.forget()


def test_away_and_back(fresh):
    api = FakeApi()
    away_mode.set_settings({"hide": [{"item": "Facecam"}, {"item": "Old Cam"}, {"item": "Gone"}],
                            "mute": ["Mic", "Desk Mic"], "guard": True})
    out = away_mode.start(api)
    assert out["away"] and out["did"] == {"hidden": 1, "muted": 1, "guard": True, "bloom": False}
    assert api.items == {"Facecam": False, "Alerts": True, "Old Cam": False}
    assert api.sounds["Mic"] and api.paused and api.on_air == "Main"
    assert away_mode.muted_by_away() == ["Mic"]
    away_mode.start(api)  # twice: the first before-state stays
    assert away_mode.back(api)["away"] is False
    assert api.items["Facecam"] and not api.items["Old Cam"]  # Old Cam was hidden before: stays hidden
    assert api.sounds == {"Mic": False, "Desk Mic": True, "Music": False}  # Desk Mic was muted before
    assert not api.paused
    assert [e[1]["away"] for e in api.events] == [True, False]


def test_back_works_after_a_restart_and_puts_the_bloom_back(fresh):
    api = FakeApi()
    away_mode.set_settings({"bloom": "BRB", "guard": False})
    away_mode.start(api)
    assert api.on_air == "BRB"
    away_mode.forget()  # SprigCast restarted: read from the file
    assert away_mode.is_away()
    away_mode.back(api)
    assert api.on_air == "Main" and not away_mode.is_away()


def test_a_guard_already_paused_is_left_paused(fresh):
    api = FakeApi()
    api.paused = True
    away_mode.start(api)
    away_mode.back(api)
    assert api.paused


def test_toggle_goes_away_then_back(fresh):
    api = FakeApi()
    away_mode.set_settings({"mute": ["Mic"], "guard": False})
    assert away_mode.toggle(api)["away"] is True
    assert away_mode.toggle(api)["away"] is False


def test_one_part_off_and_on_while_away(fresh):
    api = FakeApi()
    away_mode.set_settings({"hide": [{"item": "Facecam"}], "mute": ["Mic"], "guard": True})
    with pytest.raises(ApiError):
        away_mode.set_part(api, "mute", False)  # not away
    away_mode.start(api)
    out = away_mode.set_part(api, "mute", False)
    assert api.sounds["Mic"] is False and out["off"] == ["mute"] and out["did"]["muted"] == 0
    assert api.items["Facecam"] is False  # the rest stays away
    out = away_mode.set_part(api, "mute", True)
    assert api.sounds["Mic"] is True and out["off"] == []
    with pytest.raises(ApiError):
        away_mode.set_part(api, "webcam", True)
    away_mode.back(api)
    assert api.sounds["Mic"] is False and api.items["Facecam"] is True
    assert away_mode.settings()["mute"] == ["Mic"]  # the next Away is unchanged


def test_status_names_what_away_changes_and_a_mic_back_on(fresh):
    api = FakeApi()
    away_mode.set_settings({"hide": [{"item": "Facecam"}], "mute": ["Mic"], "bloom": "BRB"})
    assert away_mode.status()["names"] == {"hide": ["Facecam"], "mute": ["Mic"], "guard": True, "bloom": "BRB"}
    away_mode.start(api)
    away_mode.note_sound("Mic", False)
    assert away_mode.status()["micOn"] is True
    away_mode.note_sound("Mic", True)
    assert away_mode.status()["micOn"] is False
    away_mode.note_sound("Mic", False)
    away_mode.back(api)
    assert away_mode.status()["micOn"] is False
