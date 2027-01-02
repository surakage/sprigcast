"""Approve from the phone and hand-off (phone_actions.py): needs.list/allow/skip answer the same list SprigCast's
Waiting for You shows, needs.changed tells the apps, and handoff.start shows Be Right Back, then ends the stream."""

import logging

import pytest

pytest.importorskip("PySide6.QtWidgets")

from test_extension_plugins import requests  # noqa: E402,F401 (shared fixture)

from sprigcast import phone_actions  # noqa: E402
from sprigcast.control import anywhere  # noqa: E402
from sprigcast.control.native import ApiError, Later  # noqa: E402


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_the_phone_sees_allows_and_skips_what_waits_without_any_path(requests, caplog):  # noqa: F811
    vr, wallet, _said = requests
    assert vr.ask("meme", "twitch:1", "Fern", "a meme", 10, anon=True, picture="C:/Users/x/meme.png")[0]
    assert vr.ask("request", "twitch:1", "Moss", "Sing a song", 100)[0]
    out = phone_actions.needs_list()
    assert out["count"] == 2
    meme, song = out["items"]
    assert meme["name"] == "" and meme["kind"] == "meme" and "picture" not in meme
    assert song["name"] == "Moss" and song["what"] == "Sing a song" and song["cost"] == 100
    caplog.set_level(logging.INFO, logger="sprigcast.phone_actions")
    left = phone_actions._answer({"id": song["id"]}, False)
    assert [i["id"] for i in left["items"]] == [meme["id"]]
    assert wallet["twitch:1"] == 1000 - 10  # the skipped request's points came back
    assert "needs you: a request skipped from an app" in caplog.text
    assert "Moss" not in caplog.text and "Sing" not in caplog.text
    away = type("Api", (), {"caller": type("Session", (), {"anywhere": True})()})()
    assert phone_actions._answer({"id": str(meme["id"])}, True, away)["count"] == 0
    assert "needs: answered from a phone (anywhere): a meme allowed" in caplog.text
    with pytest.raises(ApiError) as twice:
        phone_actions._answer({"id": meme["id"]}, True)  # a second phone, or an old list
    assert twice.value.code == "not_found"
    with pytest.raises(ApiError):
        phone_actions._answer({"id": True}, True)


def test_plugins_own_lists_are_counts(requests, monkeypatch):  # noqa: F811
    from sprigcast import needs_you

    monkeypatch.setattr(needs_you, "_LISTS", {"tier_vote": ("Tier Vote ideas", lambda: 2, None)})
    out = phone_actions.needs_list()
    assert out == {"count": 2, "items": [], "lists": [{"key": "tier_vote", "title": "Tier Vote ideas", "count": 2}]}


def test_needs_changed_is_one_event_for_a_burst(requests, monkeypatch):  # noqa: F811
    from PySide6.QtCore import QCoreApplication, QElapsedTimer

    _app()
    sent = []

    class Server:
        native = type("Native", (), {"plugin_event": staticmethod(lambda name, data: sent.append((name, data)))})()

    clock = QElapsedTimer()
    clock.start()
    while clock.elapsed() < 300:  # a needs.changed an earlier test (a real window) still has on its way goes first
        QCoreApplication.processEvents()
    monkeypatch.setattr(phone_actions, "_state", {"server": None, "soon": False, "timer": None, "handoff": None})
    from sprigcast import needs_you

    monkeypatch.setattr(needs_you, "_HEARD", [])
    monkeypatch.setattr(requests[0], "_CHANGED", [])
    phone_actions.attach(Server())
    vr = requests[0]
    vr.ask("request", "twitch:1", "Fern", "Hydrate!", 0)
    vr.ask("request", "twitch:1", "Fern", "Say hi", 0)
    clock.restart()
    while clock.elapsed() < 600:
        QCoreApplication.processEvents()
    assert sent == [("needs.changed", {"count": 2, "waiting": 2})]


def test_the_away_phone_may_answer_and_needs_the_hold_to_hand_off():
    assert anywhere.rule("needs.allow") == anywhere.ALLOWED
    assert anywhere.rule("handoff.cancel") == anywhere.ALLOWED
    assert anywhere.refusal({"id": 1, "do": "handoff.start"})["error"]["code"] == "needs_hold"
    assert anywhere.refusal({"id": 1, "do": "handoff.start", "held": True}) is None


class Host:
    def __init__(self):
        self.live, self.stopped = True, 0

    def stream_status(self):
        return {"on": True} if self.live else None

    def stop_stream(self):
        self.stopped += 1
        self.live = False


class HandApi:
    def __init__(self, blooms=("Main", "BRB")):
        self.host, self.shown, self.later_ok = Host(), [], False
        self.blooms = blooms
        self.col = type("Col", (), {"outputs": []})()

    def run(self, name, data):
        if name == "blooms.list":
            return {"blooms": [{"name": b} for b in self.blooms]}
        if name == "bloom.current":
            return {"onAir": {"horizontal": {"name": "Main"}, "vertical": None}}
        if name == "bloom.show":
            self.shown.append(data["bloom"])
            return {}
        raise AssertionError(name)


@pytest.fixture
def hand(monkeypatch, tmp_path):
    from sprigcast import away_mode, community

    _app()
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    away_mode.forget()
    monkeypatch.setattr(phone_actions, "ENDS_IN_S", 0)
    yield
    phone_actions._state["handoff"] = None
    away_mode.forget()


def _wait(until):
    from PySide6.QtCore import QCoreApplication, QElapsedTimer

    clock = QElapsedTimer()
    clock.start()
    while not until() and clock.elapsed() < 2000:
        QCoreApplication.processEvents()


def test_hand_off_shows_be_right_back_then_ends(hand, caplog):
    caplog.set_level(logging.INFO, logger="sprigcast.phone_actions")
    api = HandApi()
    out = phone_actions.handoff_start(api, {})
    assert out == {"endsIn": 0, "bloom": "BRB", "details": None, "dry": False, "live": [],
                   "twitchTest": False} and api.shown == ["BRB"]
    with pytest.raises(ApiError):
        phone_actions.handoff_start(api, {})  # one at a time
    _wait(lambda: api.host.stopped)
    assert api.host.stopped == 1
    assert "hand-off: the stream ends in 0 s (Be Right Back on air" in caplog.text
    assert "hand-off: ended the stream on the PC" in caplog.text


def test_cancel_keeps_the_pc_live_and_not_live_is_refused(hand, caplog):
    caplog.set_level(logging.INFO, logger="sprigcast.phone_actions")
    api = HandApi(blooms=("Main",))
    assert phone_actions.handoff_start(api, {})["bloom"] is None  # no Be Right Back: what's on air stays
    assert phone_actions.handoff_cancel(api, {}) == {"canceled": True, "bloom": None}
    _wait(lambda: False)
    assert api.host.stopped == 0
    assert "hand-off: canceled" in caplog.text
    api.host.live = False
    with pytest.raises(ApiError):
        phone_actions.handoff_start(api, {})


def test_hand_off_answers_each_platforms_details(hand, monkeypatch):
    from types import SimpleNamespace

    from sprigcast.output import stream_details as sd

    api = HandApi()
    api.later_ok = True
    monkeypatch.setattr(phone_actions, "_places", lambda api: ["twitch", "youtube"])
    api.col.outputs = [SimpleNamespace(id="o1", service="twitch"), SimpleNamespace(id="o2", service="youtube")]
    api.host.stream_places = lambda: {"o1": {"on": True}}  # only Twitch is live: YouTube's details aren't asked
    api._details_keys = lambda platform: (None, None)
    api._details_out = lambda platform, d: {"platform": platform, "title": d.title, "tags": d.tags}
    monkeypatch.setattr(sd, "load", lambda platform, *keys: SimpleNamespace(title="Cozy", tags=["chill"]))
    later = phone_actions.handoff_start(api, {})
    assert isinstance(later, Later)
    from concurrent.futures import Future

    future = Future()
    future.set_result(later.job())
    out = later.then(future)
    assert out["details"] == [{"platform": "twitch", "title": "Cozy", "tags": ["chill"]}]
    assert out["live"] == ["twitch"]


def test_hand_off_names_only_the_places_the_pc_is_live_on(hand):
    """Dew 01-01: the PC live on hidden Twitch only, the phone went live on YouTube and Kick too. "live" lists only
    the outputs the PC's stream really sends to, never switched-off places."""
    from types import SimpleNamespace

    api = HandApi()
    def out(id_, service):
        return SimpleNamespace(id=id_, service=service, canvas="horizontal", key_ref=None)

    api.col.outputs = [out("t", "twitch"), out("y", "youtube"), out("k", "kick"), out("t2", "twitch")]
    api.host.stream_places = lambda: {"t": {"on": True}, "t2": {"on": True}}
    out = phone_actions.handoff_start(api, {"dry": True})
    assert out["live"] == ["twitch"] and out["twitchTest"] is False
    phone_actions._state["handoff"] = None
    api.col.outputs[0].bandwidth_test = True  # Dew 01-01: the hidden Twitch test, the phone follows it
    assert phone_actions.handoff_start(api, {"dry": True})["twitchTest"] is True


def test_each_new_one_alerts_a_linked_phone_with_the_viewers_words(requests, monkeypatch):  # noqa: F811
    from sprigcast import anywhere_alerts

    told = []
    monkeypatch.setattr(anywhere_alerts, "needs", lambda *args: told.append(args))
    vr = requests[0]
    vr.ask("meme", "twitch:1", "Fern", "Meme: Sleepy", 0, top="nap time", bottom="forever", snap="cam1")
    vr.ask("drawing", "twitch:1", "Fern", "Drawing: Small Corner", 0, anon=True)
    vr.ask("request", "twitch:1", "Moss", "Sing a song", 0, note="my favourite")
    ids = [str(i["id"]) for i in phone_actions.needs_list()["items"]]
    assert told == [(ids[0], "snap", "Fern", "nap time / forever"), (ids[1], "drawing", "", "Drawing: Small Corner"),
                    (ids[2], "request", "Moss", "my favourite")]


def test_a_dry_run_shows_be_right_back_and_puts_the_bloom_back_but_stays_live(hand, caplog):
    caplog.set_level(logging.INFO, logger="sprigcast.phone_actions")
    api = HandApi()
    assert phone_actions.handoff_start(api, {"dry": True})["dry"] is True
    _wait(lambda: len(api.shown) == 2)
    assert api.shown == ["BRB", "Main"] and api.host.stopped == 0 and api.host.live
    assert "hand-off: dry run done after" in caplog.text and "the stream stays live (bloom back)" in caplog.text


def test_a_burst_from_before_a_new_attach_never_reaches_the_new_server(requests, monkeypatch):  # noqa: F811
    """(Bramble's PR 3219) a needs.changed still on its way from an earlier window went to the next one's apps."""
    from PySide6.QtCore import QCoreApplication, QElapsedTimer

    _app()
    old, new = [], []

    def server(into):
        return type("S", (), {"native": type("N", (), {"plugin_event": staticmethod(
            lambda name, data: into.append(name))})()})()

    monkeypatch.setattr(phone_actions, "_state", {"server": server(old), "soon": False, "timer": None, "handoff": None})
    phone_actions.changed()  # on its way when the next window attaches
    monkeypatch.setattr(phone_actions, "_state", {"server": server(new), "soon": False, "timer": None, "handoff": None})
    clock = QElapsedTimer()
    clock.start()
    while clock.elapsed() < 500:
        QCoreApplication.processEvents()
    assert old == [] and new == []


def test_cancel_puts_the_bloom_before_be_right_back_back(hand, caplog):
    """(Dew, PC trial 01-01) Cancel kept the stream live but left Be Right Back on screen."""
    caplog.set_level(logging.INFO, logger="sprigcast.phone_actions")
    api = HandApi()
    phone_actions.handoff_start(api, {})
    assert phone_actions.handoff_cancel(api, {}) == {"canceled": True, "bloom": "Main"}
    assert api.shown == ["BRB", "Main"] and api.host.stopped == 0
    assert "hand-off: canceled, the stream stays live on the PC (bloom back)" in caplog.text


@pytest.mark.parametrize("dry", [False, True])
def test_each_canvas_gets_its_own_bloom_back(hand, dry):
    """(Dew, PC trial of 407b7c6c) after Cancel, the vertical canvas got the horizontal canvas's bloom."""
    from test_control_api import FakeHost, _collection

    from sprigcast.control.native import NativeApi

    col = _collection()
    col.active_scenes = {"horizontal": "chat-h", "vertical": "solo-v"}  # Chatting wide, its own Shorts tall
    api = NativeApi(FakeHost(col))
    api.host.stream_status = lambda: {"on": True}
    api.host.stop_stream = lambda: None
    phone_actions.handoff_start(api, {"dry": dry})
    assert col.active_scenes == {"horizontal": "brb-h", "vertical": "brb-v"}
    if dry:
        _wait(lambda: col.active_scenes.get("vertical") == "solo-v")
    else:
        assert phone_actions.handoff_cancel(api, {}) == {"canceled": True, "bloom": "Chatting"}
    assert col.active_scenes == {"horizontal": "chat-h", "vertical": "solo-v"}


def test_a_hand_off_whose_phone_went_keeps_the_pc_live(hand, caplog):
    """Dew 01-01 run C: the phone's link was gone before the end, and the PC ended the stream anyway."""
    from types import SimpleNamespace

    caplog.set_level(logging.INFO, logger="sprigcast.phone_actions")
    api = HandApi()
    api.caller = SimpleNamespace()
    phone_actions.handoff_start(api, {})
    api.caller.left = True  # the control server let its session go
    _wait(lambda: phone_actions._state["handoff"] is None)
    _wait(lambda: False)
    assert api.host.stopped == 0 and api.shown == ["BRB", "Main"]
    assert "the stream stays live on the PC" in caplog.text


def test_hand_off_tells_the_phone_which_youtube_broadcast_to_join(hand, monkeypatch, caplog):
    """Dew 01-01, Private test 4: the phone made a new YouTube broadcast, so the PC's watch page stayed on Be Right
    Back. The answer names the PC's live broadcast and its stream, for the phone to send to that same key."""
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sprigcast.output import keys as keys_mod
    from sprigcast.output import stream_details as sd

    caplog.set_level(logging.INFO, logger="sprigcast.phone_actions")
    api = HandApi()
    api.later_ok = True
    monkeypatch.setattr(phone_actions, "_places", lambda api: ["youtube"])
    api.col.outputs = [SimpleNamespace(id="y", service="youtube", canvas="horizontal", key_ref="ref-1")]
    api.host.stream_places = lambda: {"y": {"on": True}}
    api._details_keys = lambda platform: ("ref-1", None)
    api._details_out = lambda platform, d: {"platform": platform}
    monkeypatch.setattr(sd, "load", lambda platform, *keys: SimpleNamespace())
    monkeypatch.setattr(keys_mod, "get_key", lambda ref: "secret-key")
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("token"))
    monkeypatch.setattr(sd, "_youtube_streams_for_keys", lambda token, *keys: [{"id": "stream-9"}])
    state = {"now": "live"}
    monkeypatch.setattr(sd, "_youtube_broadcast", lambda token, stream_id: {
        "id": "video-7", "status": {"lifeCycleStatus": state["now"]}} if stream_id == "stream-9" else None)

    def answer():
        phone_actions._state["handoff"] = None
        later = phone_actions.handoff_start(api, {"dry": True})
        future = Future()
        future.set_result(later.job())
        return later.then(future)

    assert answer()["youtube"] == {"broadcastId": "video-7", "streamId": "stream-9"}
    assert "hand-off: the phone joins the PC's YouTube stream" in caplog.text
    state["now"] = "ready"  # only waiting, not live: nothing for the phone to join
    assert answer()["youtube"] is None
    assert "YouTube shows no live stream on the PC's key, the phone starts its own" in caplog.text
    assert "secret-key" not in caplog.text and "video-7" not in caplog.text
    phone_actions._state["handoff"] = None
    api.later_ok = False
    assert phone_actions.handoff_start(api, {"dry": True})["youtube"] is None  # asked without the details


def test_hand_off_looks_up_the_youtube_place_really_sending(hand, monkeypatch, caplog):
    """Briar 01-02: a horizontal YouTube place set up, only the vertical one live: the horizontal key was looked up
    and the phone made a new broadcast. Both live: the first YouTube shows live is named, the other ends."""
    from concurrent.futures import Future
    from types import SimpleNamespace

    from sprigcast.output import keys as keys_mod
    from sprigcast.output import stream_details as sd

    caplog.set_level(logging.INFO, logger="sprigcast.phone_actions")
    api = HandApi()
    api.later_ok = True
    monkeypatch.setattr(phone_actions, "_places", lambda api: ["youtube"])
    api.col.outputs = [SimpleNamespace(id="h", service="youtube", canvas="horizontal", key_ref="ref-h"),
                       SimpleNamespace(id="v", service="youtube", canvas="vertical", key_ref="ref-v")]
    api._details_keys = lambda platform: ("ref-h", "ref-v")
    api._details_out = lambda platform, d: {"platform": platform}
    monkeypatch.setattr(sd, "load", lambda platform, *keys: SimpleNamespace())
    monkeypatch.setattr(keys_mod, "get_key", lambda ref: {"ref-h": "key-h", "ref-v": "key-v"}[ref])
    monkeypatch.setattr(sd, "_with_token", lambda service, call: call("token"))
    monkeypatch.setattr(sd, "_youtube_streams_for_keys",
                        lambda token, *keys: [{"id": {"key-h": "s-h", "key-v": "s-v"}[k]} for k in keys])
    live = {"s-v": "video-v"}
    monkeypatch.setattr(sd, "_youtube_broadcast", lambda token, stream_id: {
        "id": live[stream_id], "status": {"lifeCycleStatus": "live"}} if stream_id in live else None)

    def answer(sending):
        api.host.stream_places = lambda: {i: {"on": True} for i in sending}
        phone_actions._state["handoff"] = None
        later = phone_actions.handoff_start(api, {"dry": True})
        future = Future()
        future.set_result(later.job())
        return later.then(future)["youtube"]

    assert answer(["v"]) == {"broadcastId": "video-v", "streamId": "s-v"}  # only the vertical one is live
    assert "the phone joins the PC's YouTube stream (the vertical place)" in caplog.text
    live["s-h"] = "video-h"
    assert answer(["h", "v"]) == {"broadcastId": "video-h", "streamId": "s-h"}
    assert "(the horizontal place); the vertical one ends with the PC" in caplog.text
    assert "key-h" not in caplog.text and "video-h" not in caplog.text
