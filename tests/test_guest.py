"""Guest link (P4): app side of the free, direct-only guest link (app/guest.py)."""

from __future__ import annotations

import io
import json
import urllib.error
from typing import ClassVar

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
        path = request.full_url.split("guest.slothbloom.com")[1]
        reply = routes.get((request.get_method(), path)) or routes.get((request.get_method(), path.split("?")[0]))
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


# Tools → Guest Link (user 2026-12-14): asked to join, auto-off, Add to This Bloom, Browser sound, plain logs

PATH = "/v1/rooms/abcdefghijklmnop"


def session_of(**more):
    return guest.Session(**{k: ROOM[k] for k in ("room", "key", "guest_url", "host_url")}, **more)


def test_new_links_ask_the_streamer_before_a_guest_joins():
    calls: list = []
    session = guest.new_link(opener=opener_for({("POST", "/v1/rooms"): ({**ROOM, "ask": True}, 200)}, calls))
    assert calls[0][1].endswith("/v1/rooms?ask=1") and session.ask
    older = guest.new_link(opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    assert not older.ask  # a Worker not yet redeployed: guests join straight away, as before


def test_let_in_and_turn_away_send_the_host_key():
    calls: list = []
    routes = {("POST", PATH + "/admit"): ({"ok": True}, 200), ("POST", PATH + "/refuse"): ({"ok": True}, 200)}
    session = session_of()
    assert guest.admit(session, opener=opener_for(routes, calls))
    assert guest.turn_away(session, opener=opener_for(routes, calls))
    assert [c[1].rsplit("/", 1)[1] for c in calls] == ["admit", "refuse"]
    assert all(c[0] == "POST" and c[2].get("X-host-key") == "k" * 32 for c in calls)
    assert not guest.admit(session, opener=opener_for({("POST", PATH + "/admit"): ({"error": "nobody"}, 409)}))
    assert not guest.turn_away(session, opener=opener_for({}))  # offline: the card says it didn't go through


def test_state_says_who_asks_and_that_an_idle_link_turned_off():
    session = session_of()
    asking = guest.state(session, opener=opener_for({("GET", PATH): ({"state": "asking", "guest": "Moss",
                                                                       "here": True, "asking": True}, 200)}))
    assert asking["state"] == "asking" and asking["words"] == "Moss wants to join." and asking["asking"]
    nameless = guest.state(session, opener=opener_for({("GET", PATH): ({"state": "asking", "here": True}, 200)}))
    assert nameless["words"] == "Your guest wants to join."
    off = guest.state(session, opener=opener_for({("GET", PATH): ({"error": "ended", "why": "idle"}, 404)}))
    assert off["state"] == "off" and "turned off" in off["words"]
    assert guest.state(session, opener=opener_for({("GET", PATH): ({"error": "ended"}, 404)}))["state"] == "ended"


def test_quiet_turns_a_link_off_after_idle_s_with_nobody_on_it():
    quiet = guest.Quiet(100.0)
    assert quiet.left(100.0) == guest.IDLE_S == 60
    assert not quiet.seen({"state": "waiting", "here": False}, 130.0)
    assert quiet.left(130.0) == 30
    assert not quiet.seen({"state": "unknown"}, 150.0)  # can't tell: neither runs out nor restarts
    assert quiet.seen({"state": "waiting", "here": False}, 160.0)


def test_quiet_never_turns_off_a_link_with_a_guest_and_starts_again_when_they_go():
    quiet = guest.Quiet(0.0)
    for state in ("asking", "connecting", "connected"):
        assert not quiet.seen({"state": state, "here": True}, 1000.0)
        assert quiet.left(1000.0) is None
    assert not quiet.seen({"state": "left", "here": False}, 2000.0)  # they left: the clock starts now
    assert not quiet.seen({"state": "left", "here": False}, 2059.0)
    assert quiet.seen({"state": "left", "here": False}, 2060.0)


def test_idle_seconds_match_the_worker():
    from pathlib import Path

    worker = (Path(__file__).resolve().parents[1] / "integrations" / "guest-link" / "worker.js").read_text("utf-8")
    assert f"const IDLE_MS = {guest.IDLE_S} * 1000;" in worker


def test_guest_sound_is_under_browser():
    from sprigcast.app.sound_card import type_of
    from sprigcast.audio.split import channel_of, has_sound

    collection, scene = garden()
    session = guest.start(collection, scene, opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    config = collection.source(session.source_id)
    assert config.settings["group"] == "Web Pages" and has_sound(collection, config)
    assert channel_of(config) == "Web Pages" and type_of(channel_of(config)) == "Web Pages"
    # one saved before (no group of its own) is under Browser too
    older = SourceConfig(id="page-9", kind="browser", name="Guest", settings={"url": "x", "guest": "abc"})
    assert channel_of(older) == "Web Pages"


def test_place_adds_the_guest_to_another_bloom_once():
    collection, scene = garden()
    session = guest.start(collection, scene, opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    other = Scene(id="s2", name="Other", canvas="horizontal")
    collection.scenes.append(other)
    placed, added = guest.place(collection, other, session)
    assert added and placed.source_id == session.source_id
    assert [i.source for i in other.items] == [session.source_id]
    assert guest.place(collection, other, session)[1] is False  # already there
    assert len([c for c in collection.sources if guest.is_guest(c)]) == 1
    guest.remove_leaves(collection, session.room)  # removed by hand: Add to This Bloom makes it again
    placed, added = guest.place(collection, other, session)
    assert added and guest.is_guest(collection.source(placed.source_id))


def test_place_takes_a_co_stream_page_camera_half_only():
    collection, scene = garden()
    session = guest.new_link(opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    _items, session = guest.co_stream_items(collection, session, (0, 0, 640, 360), (0, 400, 640, 360))
    other = Scene(id="s2", name="Other", canvas="horizontal")
    collection.scenes.append(other)
    guest.place(collection, other, session)
    assert other.items[0].crop == (0, 0, 0, guest.PART_H)


def test_gone_removes_the_leaf_without_asking_the_server():
    collection, scene = garden()
    session = guest.start(collection, scene, opener=opener_for({("POST", "/v1/rooms"): (ROOM, 200)}))
    assert guest.gone(collection, session, "nobody joined in time") == [session.source_id]
    assert not any(guest.is_guest(c) for c in collection.sources)


def test_logs_name_a_link_by_its_short_id_only(caplog):
    import logging

    caplog.set_level(logging.INFO, logger="sprigcast.app.guest")
    collection, scene = garden()
    routes = {("POST", "/v1/rooms"): ({**ROOM, "ask": True}, 200), ("DELETE", PATH): ({"ok": True}, 200),
              ("POST", PATH + "/admit"): ({"ok": True}, 200)}
    session = guest.start(collection, scene, opener=opener_for(routes))
    guest.admit(session, opener=opener_for(routes))
    guest.end(collection, session, opener=opener_for(routes))
    with pytest.raises(guest.GuestError):
        guest.new_link(opener=opener_for({}))  # and an error
    text = caplog.text
    assert "abcd…" in text and "made" in text and "let in" in text and "ended" in text
    assert ROOM["room"] not in text and "k" * 8 not in text and "slothbloom" not in text


def test_end_without_waiting_removes_the_leaf_now_and_tells_the_server_on_a_worker():
    import time

    collection, scene = garden()
    calls: list = []
    routes = {("POST", "/v1/rooms"): (ROOM, 200), ("DELETE", PATH): ({"ok": True}, 200)}
    session = guest.start(collection, scene, opener=opener_for(routes))
    assert guest.end(collection, session, opener=opener_for(routes, calls), wait=False) == [session.source_id]
    assert not any(guest.is_guest(c) for c in collection.sources)
    deadline = time.monotonic() + 5
    while not calls and time.monotonic() < deadline:
        time.sleep(0.01)
    assert calls and calls[0][0] == "DELETE"


def test_state_says_when_the_guest_is_in_but_the_guest_leaf_is_not():
    session = guest.Session(**{k: ROOM[k] for k in ("room", "key", "guest_url", "host_url")})
    path = ("GET", "/v1/rooms/abcdefghijklmnop")
    body = {"state": "waiting", "guest": "Moss", "here": True, "host": False, "device": "Android, Chrome",
            "detail": ""}
    read = guest.state(session, opener=opener_for({path: (body, 200)}))
    assert read["state"] == "no_leaf" and "Add to This Bloom" in read["words"] and "Moss" in read["words"]
    assert read["device"] == "Android, Chrome" and read["host"] is False
    quiet = guest.Quiet(0.0)
    assert not quiet.seen(read, 999.0)  # someone is waiting: never turned off for being idle
    for older in ({"state": "waiting", "guest": "Moss", "here": True},  # a Worker too old to say
                  {"state": "waiting", "here": False, "host": False}):  # nobody here yet: plain waiting
        assert guest.state(session, opener=opener_for({path: (older, 200)}))["state"] == "waiting"
    on = guest.state(session, opener=opener_for({path: ({"state": "connected", "here": True, "host": True,
                                                          "detail": "connected: host/host udp, 3 ms"}, 200)}))
    assert on["state"] == "connected" and on["detail"] == "connected: host/host udp, 3 ms"


class FakeConnection:
    made: ClassVar[list] = []

    def __init__(self, host, timeout=None):
        self.host, self.sent, self.closed = host, [], False
        FakeConnection.made.append(self)

    def request(self, method, path, headers=None):
        if getattr(self, "drop_next", False):
            self.drop_next = False
            raise ConnectionResetError("server closed it")
        self.sent.append((method, path, dict(headers or {})))

    def getresponse(self):
        class R:
            status, will_close = 200, False

            def read(self):
                return json.dumps({"state": "waiting"}).encode()
        return R()

    def close(self):
        self.closed = True


def test_status_reads_keep_one_connection_open(monkeypatch):
    import http.client
    import urllib.request

    FakeConnection.made = []
    monkeypatch.setattr(http.client, "HTTPSConnection", FakeConnection)
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    monkeypatch.setattr(guest, "_kept", guest._Kept())
    session = guest.Session(**{k: ROOM[k] for k in ("room", "key", "guest_url", "host_url")})
    for _ in range(5):
        assert guest.state(session)["state"] == "waiting"
    assert len(FakeConnection.made) == 1  # one handshake, not one every POLL_S
    conn = FakeConnection.made[0]
    assert [s[:2] for s in conn.sent] == [("GET", "/v1/rooms/abcdefghijklmnop")] * 5
    assert conn.sent[0][2]["x-host-key"] == "k" * 32
    conn.drop_next = True  # the server closed it meanwhile: opened again once, the read still answers
    assert guest.state(session)["state"] == "waiting"
    assert len(FakeConnection.made) == 2 and conn.closed
    guest._kept.close()
    assert FakeConnection.made[1].closed


def test_status_reads_go_through_a_set_proxy(monkeypatch):
    """A kept connection goes direct, so with a proxy set the reads stay on urlopen (which uses it)."""
    import urllib.request

    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"https": "http://proxy:8080"})
    assert not guest._plain_network()
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"http": "http://proxy:8080"})
    assert guest._plain_network()
