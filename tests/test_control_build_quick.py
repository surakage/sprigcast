"""The Control API for 2026-12-16's changes: Build's faster setup (Quick Layout, Start From Other Canvas, a sprig
into many blooms, a copy just for one bloom, Swap With), the Chat Bot's Saps, and web page smart links."""

import pytest
from test_control_api import FakeHost, _collection

from sprigcast.control.native import FEATURES, ApiError, NativeApi
from sprigcast.core.scene import SceneItem, SourceConfig


@pytest.fixture
def api():
    return NativeApi(FakeHost(_collection()))


def test_sprig_into_many_blooms(api):
    out = api.run("sprig.addToBlooms", {"sprig": "Frame", "blooms": ["BRB", "Chatting"]})
    assert out["added"] == ["BRB"] and out["skipped"] == ["Chatting"]  # Chatting shows it already
    for bloom in ("brb-h", "brb-v"):
        placed = [api.col.source(i.source) for i in api.col.scene(bloom).items]
        assert [p.settings["scene"] for p in placed] == ["p-frame"]
    with pytest.raises(ApiError) as caught:
        api.run("sprig.addToBlooms", {"sprig": "Frame", "blooms": []})
    assert caught.value.code == "bad_request"


def test_sprig_copy_for_one_bloom(api):
    out = api.run("sprig.copyForBloom", {"sprig": "Frame", "bloom": "Chatting"})
    assert out["sprigId"] != "p-frame"
    placement = api.col.source("frame-h")
    assert placement.settings["scene"] == out["sprigId"]
    with pytest.raises(ApiError) as caught:
        api.run("sprig.copyForBloom", {"sprig": "Frame", "bloom": "BRB"})
    assert caught.value.code == "not_allowed"


def test_item_swap_keeps_the_place(api):
    item = api.col.scene("p-frame").items[0]
    item.x, item.y = 10.0, 5.0
    out = api.run("item.swap", {"sprig": "Frame", "item": "Cam", "source": "Alert"})
    assert out["swapped"] == 1 and item.source == "alert" and (item.x, item.y) == (10.0, 5.0)


def test_quick_layout(api):
    col = api.col
    col.sources += [SourceConfig(id="webcam", kind="camera", name="Webcam"),
                    SourceConfig(id="game", kind="game_capture", name="Game")]
    col.scene("p-frame").items += [SceneItem(source="game"), SceneItem(source="webcam")]
    api.host.source_sizes = lambda: {"webcam": (1280, 720), "game": (1920, 1080)}
    out = api.run("bloom.quickLayout", {"sprig": "Frame", "layout": "camCorner"})
    assert out["moved"] == {"horizontal": 2} and "items" in api.host.commits
    with pytest.raises(ApiError) as caught:
        api.run("bloom.quickLayout", {"sprig": "Frame", "layout": "sideways"})
    assert caught.value.code == "bad_request"


def test_start_from_other_canvas_answers(api):
    assert api.run("bloom.startFromCanvas", {"bloom": "Chatting", "shape": "vertical"})["placed"] >= 0
    with pytest.raises(ApiError):
        api.run("bloom.startFromCanvas", {"bloom": "Chatting", "shape": "both"})


def test_saps_never_send_keys_or_links(api, monkeypatch):
    from sprigcast import chat_bot, chat_sap
    from sprigcast.core import workers

    saps = [{"name": "apex", "url": "https://api.example.com/rp?key=SECRET", "cache_s": 30, "style": "commas",
             "key_in": "query:auth", "has_key": True, "preset": "apex"}]
    monkeypatch.setattr(chat_bot, "load", lambda: {"saps": saps})
    out = api.run("chatbot.saps", {})
    assert out == {"saps": [{"name": "apex", "site": "api.example.com", "style": "commas", "cacheS": 30,
                             "hasKey": True, "preset": "apex"}]}
    assert "SECRET" not in str(out)
    asked = []
    monkeypatch.setattr(workers, "run", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(chat_sap, "fill", lambda template, link, fetch=True: "12,394" if not fetch else "")
    assert api.run("chatbot.sap", {"sap": "apex", "field": "rp"})["value"] == "12,394"
    assert asked and asked[0][1] == "{sap:apex.rp|}"
    with pytest.raises(ApiError) as caught:
        api.run("chatbot.sap", {"sap": "nope"})
    assert caught.value.code == "not_found"


def test_web_page_smart_link_and_sound(api):
    out = api.run("source.new", {"name": "Alerts", "kind": "browser",
                                 "settings": {"url": "https://streamlabs.com/alert-box/v3/abc"}})
    assert out["recognized"] == {"page": "Alerts", "service": "Streamlabs"}
    assert (out["settings"]["width"], out["settings"]["height"]) == (800, 600)
    out = api.run("source.new", {"name": "Quiet", "kind": "browser",
                                 "settings": {"url": "https://example.com", "sound": "off"}})
    assert out["recognized"] is None and out["settings"]["mute"] is True and "sound" not in out["settings"]
    with pytest.raises(ApiError) as caught:
        api.run("source.set", {"source": "Quiet", "settings": {"sound": "loud"}})
    assert caught.value.code == "bad_request"


def test_features_name_them():
    assert "build.quick" in FEATURES and "chatbot.saps" in FEATURES
