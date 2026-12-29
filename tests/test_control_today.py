"""The Control API for 2026-12-15's app changes (user: "also update the api as well with all the changes"): Sound
types (Browser is Web Pages now), clip length and tracks, and Auto Mod's ban log and defaults."""

from concurrent.futures import Future

import pytest
from test_control_api import FakeHost, _collection

from sprigcast.control.native import FEATURES, ApiError, Later, NativeApi


@pytest.fixture
def api():
    col = _collection()
    col.sources[0].settings = {**col.sources[0].settings, "group": "Voice"}
    col.sources[1].settings = {**col.sources[1].settings, "group": "Gone type"}
    return NativeApi(FakeHost(col))


def test_sounds_say_their_type_and_the_types(api):
    out = api.run("sounds.list", {})
    by_id = {s["id"]: s for s in out["sounds"]}
    assert by_id["mic"]["type"] == "Voice" and by_id["desk"]["type"] == "Other"  # a removed type shows as Other
    assert {"name": "Web Pages", "color": "teal"} in out["soundTypes"]
    assert all(t["name"] != "Browser" for t in out["soundTypes"])


def test_sound_type_takes_the_old_browser_name(api):
    assert api.run("sound.type", {"sound": "Desktop audio", "type": "game"})["type"] == "Game"
    assert api.col.sources[1].settings["group"] == "Game"
    assert api.run("sound.type", {"sound": "Mic", "type": "Browser"})["type"] == "Web Pages"  # (renamed 2026-12-15)
    with pytest.raises(ApiError) as caught:
        api.run("sound.type", {"sound": "Mic", "type": "Nope"})
    assert caught.value.code == "not_found"


def test_clips_length_and_tracks(api):
    out = api.run("clips.status", {})
    assert out["tracks"] == [0] and out["trackNames"][0] == "Clips Mix" and len(out["trackNames"]) == 6
    out = api.run("clips.set", {"seconds": 90, "tracks": [3, 1, 1]})
    assert out["seconds"] == 90 and out["tracks"] == [1, 3]
    assert api.col.recording.replay_seconds == 90 and api.col.recording.clip_tracks == [1, 3]
    for bad in ({"seconds": 4}, {"seconds": 601}, {"tracks": []}, {"tracks": [6]}, {"tracks": [True]}, {}):
        with pytest.raises(ApiError) as caught:
            api.run("clips.set", bad)
        assert caught.value.code == "bad_request"
    assert api.col.recording.replay_seconds == 90


def test_clips_set_on_still_works_alone(api):
    asked = []
    api.host.clips_ready = lambda: False
    api.host.set_clips = lambda on: asked.append(on)
    assert api.run("clips.set", {"on": True})["on"] is True  # the window starts them a moment later
    assert asked == [True]


def test_clips_set_answers_what_was_asked_not_the_state_before(api):
    """Dew, build 11 on the PC: off was answered on: true (the window turns clips off a moment later)."""
    ready = {"on": True}
    api.host.clips_ready = lambda: ready["on"]
    api.host.set_clips = lambda on: None  # deferred: the state changes after the answer
    assert api.run("clips.set", {"on": False})["on"] is False
    ready["on"] = False
    assert api.run("clips.set", {"on": True})["on"] is True
    assert api.run("clips.set", {"seconds": 60})["on"] is False  # nothing asked about on: the state as it is


class Mod:
    def __init__(self):
        self.rows = [{"id": "ban-2", "when": 2.0, "platform": "twitch", "user": "spammer", "rule": "bot",
                      "text": "cheap viewers", "places": ["twitch"], "undone": False},
                     {"id": "ban-1", "when": 1.0, "platform": "kick", "user": "x", "rule": "sales", "text": "",
                      "places": ["kick"], "undone": True}]
        self.settings = {"words": ["a"]}
        self.undone, self.queued = [], []

    def bans(self):
        return [dict(r) for r in self.rows]

    def undo(self, ban_id):
        self.undone.append(ban_id)
        return ban_id == "ban-2"

    def undo_soon(self, ban_id, done=None):
        self.queued.append(ban_id)

    def missing(self, key):
        return [w for w in ("a", "b", "c") if w not in self.settings[key]]

    def get(self):
        return dict(self.settings)

    def apply(self, data):
        self.settings.update(data)
        return self.settings


@pytest.fixture
def mod(monkeypatch):
    from sprigcast.chat import automod

    one = Mod()
    monkeypatch.setattr(automod, "one", lambda: one)
    return one


def test_automod_ban_log_and_undo(api, mod):
    assert [b["id"] for b in api.run("automod.bans", {})["bans"]] == ["ban-2", "ban-1"]
    assert api.run("automod.unban", {"ban": "ban-2"}) == {"queued": True} and mod.queued == ["ban-2"]
    api.later_ok = True
    later = api.run("automod.unban", {"ban": "ban-2"})
    assert isinstance(later, Later)
    future = Future()
    future.set_result(later.job())
    assert later.then(future) == {"undone": True}
    with pytest.raises(ApiError) as caught:
        api.run("automod.unban", {"ban": "ban-1"})
    assert caught.value.code == "busy"  # already undone
    with pytest.raises(ApiError) as caught:
        api.run("automod.unban", {"ban": "ban-9"})
    assert caught.value.code == "not_found"


def test_automod_add_missing_defaults(api, mod):
    assert api.run("automod.addDefaults", {"list": "words"}) == {"added": ["b", "c"]}
    assert mod.settings["words"] == ["a", "b", "c"]
    assert api.run("automod.addDefaults", {"list": "words"}) == {"added": []}
    with pytest.raises(ApiError):
        api.run("automod.addDefaults", {"list": "rules"})


def test_features():
    assert {"sound.type", "clips.length", "automod.bans"} <= set(FEATURES)
