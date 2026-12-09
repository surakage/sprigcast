"""Guest link (P4): app side of the free, direct-only guest link (app/guest.py)."""

from __future__ import annotations

import io
import json
import urllib.error

import pytest

from sprigcast.app import guest
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig


class Reply(io.BytesIO):
    def __init__(self, body: dict, status: int = 200):
        super().__init__(json.dumps(body).encode())
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def opener_for(routes: dict, calls: list | None = None):
    def opener(request, timeout=None):
        if calls is not None:
            calls.append((request.get_method(), request.full_url, dict(request.header_items())))
        reply = routes.get((request.get_method(), request.full_url.split("guest.slothbloom.com")[1]))
        if reply is None:
            raise urllib.error.URLError("offline")
        body, status = reply
        if status >= 400:
            raise urllib.error.HTTPError(request.full_url, status, "no", {}, io.BytesIO(json.dumps(body).encode()))
        return Reply(body, status)
    return opener


ROOM = {"room": "abcdefghijklmnop", "key": "k" * 32, "guest_url": "https://guest.slothbloom.com/g/abcdefghijklmnop",
        "host_url": "https://guest.slothbloom.com/h#abcdefghijklmnop." + "k" * 32}


def garden() -> tuple[SceneCollection, Scene]:
    collection = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    scene = Scene(id="s1", name="Bloom", canvas="horizontal")
    collection.scenes.append(scene)
    return collection, scene


def test_start_adds_one_leaf_showing_only_the_host_page():
    collection, scene = garden()
    before = len(scene.items)
    session = guest.start(collection, scene, opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    assert session.guest_url.endswith("/g/abcdefghijklmnop")
    assert "k" * 32 not in session.guest_url  # the key never goes to the guest
    config = next(c for c in collection.sources if c.id == session.source_id)
    assert guest.is_guest(config)
    assert config.settings["url"] == ROOM["host_url"]
    assert config.settings["audio_to_mixer"] and config.settings["keep_running"]
    assert len(scene.items) == before + 1
    item = scene.items[-1]
    canvas = collection.canvas(scene.canvas)
    assert item.x >= 0 and item.y >= 0 and 1280 * item.scale <= canvas.width


def test_end_tells_the_server_and_removes_the_leaf_everywhere():
    collection, scene = garden()
    calls: list = []
    routes = {("POST", "/v1/rooms"): (ROOM, 200), ("DELETE", "/v1/rooms/abcdefghijklmnop"): ({"ok": True}, 200)}
    session = guest.start(collection, scene, opener=opener_for(routes, calls))
    other = Scene(id="s2", name="Other", canvas="horizontal", items=[SceneItem(source=session.source_id)])
    collection.scenes.append(other)
    gone = guest.end(collection, session, opener=opener_for(routes, calls))
    assert gone == [session.source_id]
    assert not any(guest.is_guest(c) for c in collection.sources)
    assert all(i.source != session.source_id for s in collection.scenes for i in s.items)
    method, _url, headers = calls[-1]
    assert method == "DELETE" and headers.get("X-host-key") == "k" * 32


def test_end_removes_the_leaf_even_offline():
    collection, scene = garden()
    session = guest.start(collection, scene, opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    assert guest.end(collection, session, opener=opener_for({})) == [session.source_id]


@pytest.mark.parametrize(("routes", "words"), [
    ({}, "internet connection"),
    ({("POST", "/v1/rooms"): ({"error": "too_many"}, 429)}, "Wait a minute"),
    ({("POST", "/v1/rooms"): ({"error": "not_made"}, 500)}, "didn't answer"),
])
def test_new_link_failures_have_plain_words(routes, words):
    with pytest.raises(guest.GuestError, match=words):
        guest.new_link(opener=opener_for(routes))


def test_state_words_and_tips_only_when_the_network_blocks_it():
    session = guest.Session(**{k: ROOM[k] for k in ("room", "key", "guest_url", "host_url")})
    path = ("GET", "/v1/rooms/abcdefghijklmnop")
    failed = guest.state(session, opener=opener_for({path: ({"state": "failed", "guest": "Moss", "here": True}, 200)}))
    assert failed["words"] == guest.FAILED and failed["tips"] == list(guest.TIPS)
    on = guest.state(session, opener=opener_for({path: ({"state": "connected", "guest": "Moss", "here": True}, 200)}))
    assert on["words"] == "Moss is on." and on["tips"] == []
    assert guest.state(session, opener=opener_for({path: ({"error": "ended"}, 404)}))["state"] == "ended"
    assert guest.state(session, opener=opener_for({}))["state"] == "unknown"
    waiting = guest.state(session, opener=opener_for({path: ({"state": "connecting"}, 200)}))
    assert waiting["words"] == "Connecting to Your guest…"


def test_tidy_removes_leftover_guest_leaves_only():
    collection, scene = garden()
    keep = SourceConfig(id="page-1", kind="browser", name="Alerts", settings={"url": "https://example.com"})
    left = SourceConfig(id="page-2", kind="browser", name="Guest", settings={"url": "x", "guest": "abc"})
    collection.sources += [keep, left]
    scene.items += [SceneItem(source="page-1"), SceneItem(source="page-2")]
    assert guest.tidy(collection) == ["page-2"]
    assert [c.id for c in collection.sources if c.kind == "browser"] == ["page-1"]
    assert guest.tidy(collection) == []


def test_same_failure_words_as_the_guest_page():
    from pathlib import Path

    worker = (Path(__file__).resolve().parents[1] / "integrations" / "guest-link" / "worker.js").read_text("utf-8")
    assert guest.FAILED in worker
    for tip in guest.TIPS:
        assert tip in worker
    assert "turn:" not in worker.lower()  # free: no TURN relay
