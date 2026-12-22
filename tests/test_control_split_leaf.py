"""The Control API for App Split (Tools → Sound → App Split) and Leaf Record (a leaf's own file next to the recording)."""

import pytest
from test_control_api import FakeHost, _collection

from sprigcast.control.native import FEATURES, ApiError, NativeApi
from sprigcast.core.scene import SourceConfig


@pytest.fixture
def api():
    col = _collection()
    col.sources.append(SourceConfig(id="webcam", kind="camera", name="Webcam", settings={}))
    return NativeApi(FakeHost(col))


def channel(out, name):
    return next(c for c in out["channels"] if c["name"] == name)


def test_split_lists_the_four_channels(api):
    out = api.run("audioSplit.get", {})
    assert [c["name"] for c in out["channels"]] == ["Music", "SFX", "TTS", "Voice"]
    assert out["modes"] == ["stream", "me", "both"] and isinstance(out["on"], bool)


def test_split_add_app_set_channel_and_remove(api):
    out = api.run("audioSplit.addApp", {"channel": "music", "app": "Spotify.exe"})
    music = channel(out, "Music")
    assert music["apps"] and music["soundIds"]
    out = api.run("audioSplit.setChannel", {"channel": "Music", "mode": "both", "headphoneDb": -12, "streamDb": -6})
    music = channel(out, "Music")
    assert music["mode"] == "both" and music["headphoneDb"] == -12 and music["streamDb"] == -6
    out = api.run("audioSplit.setChannel", {"channel": "Music", "on": False})
    assert channel(out, "Music")["on"] is False
    assert "sound" in api.host.commits
    out = api.run("audioSplit.removeApp", {"app": "Spotify.exe"})
    assert channel(out, "Music")["apps"] == []
    with pytest.raises(ApiError) as caught:
        api.run("audioSplit.removeApp", {"app": "Spotify.exe"})
    assert caught.value.code == "not_found"


def test_split_master_switch_and_bad_fields(api):
    first = api.run("audioSplit.get", {})["on"]
    assert api.run("audioSplit.toggle", {})["on"] is (not first)
    assert api.run("audioSplit.set", {"on": first})["on"] is first
    for bad, code in (({"channel": "Game", "on": True}, "not_found"), ({"channel": "Music"}, "bad_request"),
                      ({"channel": "Music", "mode": "loud"}, "bad_request")):
        with pytest.raises(ApiError) as caught:
            api.run("audioSplit.setChannel", bad)
        assert caught.value.code == code


def test_leaf_record_on_off_and_limits(api):
    api.host.rec = None
    out = api.run("leafRecord.set", {"leaf": "Webcam"})
    assert [leaf["leafId"] for leaf in out["leaves"]] == ["webcam"] and out["most"] >= 1
    with pytest.raises(ApiError) as caught:
        api.run("leafRecord.set", {"leaf": "Cam", "on": True})  # a colour can't record on its own
    assert caught.value.code == "not_allowed" and caught.value.extra.get("reason") == "kind"
    api.host.rec = {"file": "x.mkv"}
    with pytest.raises(ApiError) as caught:
        api.run("leafRecord.set", {"leaf": "Webcam", "on": False})
    assert caught.value.code == "busy"
    assert api.run("leafRecord.set", {"leaf": "Webcam", "on": True})["recording"] is True  # no change: fine
    api.host.rec = None
    assert api.run("leafRecord.set", {"leaf": "Webcam", "on": False})["leaves"] == []


def test_leaf_record_send_sound(api):
    api.host.rec = None
    with pytest.raises(ApiError) as caught:
        api.run("leafRecord.sendSound", {"sound": "Mic", "leaf": "Webcam"})
    assert caught.value.extra.get("reason") == "not_recorded"
    api.run("leafRecord.set", {"leaf": "Webcam", "on": True})
    out = api.run("leafRecord.sendSound", {"sound": "Mic", "leaf": "Webcam"})
    assert out["leaves"][0]["sounds"] == [{"soundId": "mic", "sound": "Mic"}]
    assert api.col.source("mic").settings["leaf_records"] == ["webcam"]
    out = api.run("leafRecord.sendSound", {"sound": "Mic", "leaf": "Webcam", "on": False})
    assert api.col.source("mic").settings["leaf_records"] == []


def test_features_name_them():
    assert "audio.split" in FEATURES and "leaf.record" in FEATURES
