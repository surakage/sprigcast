"""The SprigCast API: our own control language on ws://…/sprigcast."""

import json
import logging
from datetime import datetime
from pathlib import Path

import pytest

from sprigcast.control.native import ApiError, NativeApi, NativeSession
from sprigcast.control.protocol import Close, auth_string
from sprigcast.core.scene import HUG, HUG_THING, PART_KIND, Filter, Scene, SceneItem, SourceConfig
from test_control_api import FakeHost, _collection, _qt, _wait


def _api():
    col = _collection()
    col.source("cam").filters.append(Filter(id="f-blur", kind="color_correction", name="Colour"))
    host = FakeHost(col)
    return NativeApi(host), host


def _ok(api, name, /, **data):
    try:
        return api.run(name, data)
    except ApiError as exc:
        raise AssertionError(f"{name} failed: {exc.code} {exc.message}") from None


def _fails(api, name, /, **data):
    with pytest.raises(ApiError) as info:
        api.run(name, data)
    return info.value.code


def test_actions_describe_themselves():
    api, _ = _api()
    listed = {a["do"]: a for a in _ok(api, "app.actions")["actions"]}
    assert {"bloom.show", "item.toggle", "sound.mute", "filter.set", "source.set", "stream.toggle",
            "clip.save", "sprig.state"} <= set(listed)
    assert "bloom.lineUp" not in listed and "studio.set" not in listed  # no Studio mode
    assert listed["bloom.show"]["fields"]["shape"].startswith("?")
    assert _ok(api, "app.info")["shapes"] == ["horizontal", "vertical"]
    from sprigcast import display_version

    info = _ok(api, "app.info")
    assert info["build"].startswith(display_version(info["version"]))  # "Beta 0.4", or "Beta 0.4 test build …"
    assert _fails(api, "nope.nothing") == "unknown_action"


def test_blooms_in_both_shapes_or_one():
    api, host = _api()
    blooms = _ok(api, "blooms.list")["blooms"]
    assert [b["name"] for b in blooms] == ["Chatting", "BRB", "Shorts"]
    assert blooms[0]["shapes"] == {"horizontal": "chat-h", "vertical": "chat-v"} and blooms[0]["onAir"] == ["horizontal", "vertical"]
    _ok(api, "bloom.show", bloom="BRB")
    assert host.collection.active_scenes == {"horizontal": "brb-h", "vertical": "brb-v"}
    _ok(api, "bloom.show", bloom="Chatting", shape="vertical")
    assert host.collection.active_scenes == {"horizontal": "brb-h", "vertical": "chat-v"}
    assert _fails(api, "bloom.show", bloom="Shorts", shape="horizontal") == "not_found"
    assert _fails(api, "bloom.show", bloom="Frame") == "not_allowed"  # a sprig
    assert _fails(api, "bloom.show", bloom="BRB", shape="sideways") == "bad_request"
    assert _fails(api, "bloom.show") == "bad_request"
    assert _fails(api, "bloom.lineUp", bloom="Chatting") == "unknown_action"  # Studio mode is gone


def test_items_and_sprigs():
    api, host = _api()
    col = host.collection
    assert _ok(api, "item.hide", bloom="Chatting", item="Alert") == {"visible": False}
    assert not col.scene("chat-h").items[2].visible and not col.scene("chat-v").items[2].visible
    _ok(api, "item.show", bloom="Chatting", item="Alert", shape="vertical")
    assert col.scene("chat-v").items[2].visible and not col.scene("chat-h").items[2].visible
    # A sprig placed in both shapes is one item (its id is the sprig's id).
    assert _ok(api, "item.toggle", bloom="Chatting", item="p-frame") == {"visible": False}
    assert not col.scene("chat-h").items[1].visible and not col.scene("chat-v").items[1].visible
    listed = _ok(api, "items.list", bloom="Chatting")["shapes"]
    assert [i["name"] for i in listed["horizontal"]] == ["Alert", "Frame", "Cam"] and listed["horizontal"][1]["sprig"]
    _ok(api, "item.hide", sprig="Frame", item="Cam")
    assert not col.scene("p-frame").items[0].visible
    assert _fails(api, "item.hide", bloom="Chatting", item="Nope") == "not_found"
    _ok(api, "sprig.state", sprig="Frame", state="Quiet")
    assert col.scene("p-frame").state == "Quiet"
    _ok(api, "sprig.state", sprig="Frame", state=None)
    assert col.scene("p-frame").state is None
    assert _fails(api, "sprig.state", sprig="Frame", state="Loud") == "not_found"


def test_sounds_filters_and_sources():
    api, host = _api()
    col = host.collection
    assert _ok(api, "sound.mute", sound="Mic")["muted"] is True
    assert _ok(api, "sound.mute", sound="Mic")["muted"] is False  # no muted: toggle
    assert _ok(api, "sound.volume", sound="Mic", change=-3)["volumeDb"] == -9.0
    assert _ok(api, "sound.volume", sound="Mic", db=100)["volumeDb"] == 26.0  # kept in range
    assert _fails(api, "sound.mute", sound="Cam") == "not_allowed"
    assert _fails(api, "sound.volume", sound="Mic", db="loud") == "bad_request"
    # Filters by name, id or kind; settings merge.
    out = _ok(api, "filter.set", source="Cam", filter="Colour", on=False, settings={"saturation": 0.4})
    assert out["on"] is False and out["settings"]["saturation"] == 0.4 and out["settings"]["gamma"] == 0.0
    assert _fails(api, "filter.set", source="Cam", filter="Colour", settings={"sparkle": 1}) == "bad_request"
    # A setting of the wrong type or out of range is refused (a list for a number was saved and ended the
    # drawing thread at every start, sim PC 2026-11-28).
    for wrong in ([], "lots", None, True, float("nan"), 99):
        if wrong is None:
            continue
        assert _fails(api, "filter.set", source="Cam", filter="Colour", settings={"saturation": wrong}) == "bad_request"
    assert _fails(api, "filter.set", source="Cam", filter="Colour", settings={"color": 5}) == "bad_request"
    assert _ok(api, "filter.toggle", source="Cam", filter="color_correction")["on"] is True
    kinds = {k["kind"] for k in _ok(api, "filters.kinds")["kinds"]}
    assert "color_correction" in kinds
    assert _fails(api, "filter.add", source="Cam", kind="color_correction") == "not_allowed"  # one per video kind
    added = _ok(api, "filter.add", source="Mic", kind=next(k["kind"] for k in _ok(api, "filters.kinds")["kinds"]
                                                         if k["media"] == "audio"))
    assert col.source("mic").filters[-1].id == added["id"]
    _ok(api, "filter.move", source="Mic", filter=added["id"], index=0)
    _ok(api, "filter.remove", source="Mic", filter=added["id"])
    assert col.source("mic").filters == []
    _ok(api, "source.set", source="Alert", settings={"color": "#00ff00ff"})
    assert col.source("alert").settings["color"] == "#00ff00ff"
    _ok(api, "source.rename", source="Alert", name="Follow alert")
    assert col.source("alert").name == "Follow alert"


def test_outputs_and_transitions():
    api, host = _api()
    assert _ok(api, "stream.toggle") == {"on": True, "places": []}
    assert _fails(api, "stream.start") == "busy"
    assert _ok(api, "stream.status")["on"] is True
    _ok(api, "stream.stop")
    _ok(api, "record.start")
    assert _ok(api, "record.stop") == {"file": "C:/rec.mkv", "files": ["C:/rec.mkv"]}
    first = _ok(api, "clip.save")
    assert (first["saved"], first["started"], first["clip"]) == ([], True, False)
    assert "No clip was saved" in first["note"] and "clips.changed" in first["note"]
    assert _ok(api, "clip.save") == {"saved": ["clip.mkv"], "started": False, "clip": True}
    assert _ok(api, "transition.set", kind="leaf", ms=500) == {"kind": "leaf", "ms": 500, "easing": "smooth",
                                                              "unmatched": "fade"}
    assert _ok(api, "transition.set", kind="move", easing="spring", unmatched="slide")["easing"] == "spring"
    assert api.col.transition.unmatched == "slide" and api.col.transition.duration_ms == 500
    assert _fails(api, "transition.set", easing="bouncy") == "bad_request"
    assert _fails(api, "transition.set", unmatched="melt") == "bad_request"
    assert {"easings", "unmatched_choices"} <= set(_ok(api, "transition.get"))
    _ok(api, "transition.set", kind="leaf")
    assert _fails(api, "transition.set", kind="spin") == "bad_request"


def test_events_in_our_words():
    api, host = _api()
    col = host.collection
    assert api.changes() == []
    col.set_active("brb-h")
    col.source("mic").settings["muted"] = True
    col.source("cam").filters[0].enabled = False
    col.scene("chat-v").items[2].visible = False
    host.live = {"seconds": 1.0}
    events = {name: data for name, data in api.changes()}
    assert events["bloom.shown"]["bloom"] == "BRB"
    assert events["sound.changed"]["muted"] is True
    assert events["filter.changed"]["on"] is False and events["filter.changed"]["source"] == "Cam"
    assert events["item.changed"] == {"bloom": "Chatting", "bloomId": "chat-h", "shape": "vertical", "item": "Alert",
                                      "itemId": "alert", "visible": False}
    assert events["stream.changed"] == {"on": True}
    assert api.changes() == []
    # The half-second watch: the settings as last written out (an edit or a request asks for a full look).
    col.source("mic").settings["gate"] = 0.5
    assert api.changes(full=False) == []
    assert [name for name, _ in api.changes()] == ["source.changed"]
    col.sources.remove(col.source("mic"))
    api.changes(full=False)  # a source gone between two looks is never named from the old one


def test_a_stream_ended_and_started_again_between_two_looks_says_both():
    api, host = _api()
    host.stream_key = lambda: host.key
    host.key, host.live = 1, {"seconds": 1.0}
    api.changes()
    assert [e for e in api.changes() if e[0] == "stream.changed"] == []
    host.key = 2  # stopped and started again before the next look
    assert [e for e in api.changes() if e[0] == "stream.changed"] == [("stream.changed", {"on": False}),
                                                                       ("stream.changed", {"on": True})]
    host.key, host.live = 0, None
    assert [e for e in api.changes() if e[0] == "stream.changed"] == [("stream.changed", {"on": False})]


def test_session_password_and_requests():
    api, _ = _api()
    session = NativeSession(api=api, password="leafy")
    hello = json.loads(session.hello())["hello"]
    assert hello["app"] == "SprigCast" and hello["auth"]
    wrong = list(session.receive(json.dumps({"auth": "nope"})))
    assert isinstance(wrong[0], Close) and wrong[0].code == 4009
    answer = auth_string("leafy", hello["auth"]["salt"], hello["auth"]["challenge"])
    out = [json.loads(m) for m in session.receive(json.dumps({"auth": answer, "events": ["bloom"],
                                                              "id": "1", "do": "bloom.show", "bloom": "BRB"}))]
    assert out[0]["welcome"]["events"] == ["bloom"]
    assert out[1]["id"] == "1" and out[1]["ok"] is True
    [fail] = [json.loads(m) for m in session.receive(json.dumps({"id": 2, "do": "bloom.show", "bloom": "Nope"}))]
    assert fail == {"id": 2, "ok": False, "error": {"code": "not_found", "message": "No bloom called 'Nope'.",
                                                    "what": "bloom", "name": "Nope"}}
    assert session.event("sound.changed", {}) is None  # not subscribed
    assert json.loads(session.event("bloom.shown", {"bloom": "BRB"})) == {"event": "bloom.shown", "bloom": "BRB"}


def test_both_doors_on_one_port():
    app = _qt()
    from PySide6.QtCore import QUrl
    from PySide6.QtWebSockets import QWebSocket

    from sprigcast.app.control_server import ControlServer
    from sprigcast.control.api import ControlApi

    host = FakeHost(_collection())
    server = ControlServer(ControlApi(host), native=NativeApi(host))
    assert server.start(0)
    ours, obs = QWebSocket(), QWebSocket()
    got_ours, got_obs = [], []
    ours.textMessageReceived.connect(lambda t: got_ours.append(json.loads(t)))
    obs.textMessageReceived.connect(lambda t: got_obs.append(json.loads(t)))
    try:
        ours.open(QUrl(f"ws://127.0.0.1:{server.port}/sprigcast"))
        obs.open(QUrl(f"ws://127.0.0.1:{server.port}"))
        assert _wait(app, lambda: got_ours and got_obs)
        assert "hello" in got_ours[0] and got_obs[0]["op"] == 0
        obs.sendTextMessage(json.dumps({"op": 1, "d": {"rpcVersion": 1}}))
        ours.sendTextMessage(json.dumps({"events": "all"}))
        assert _wait(app, lambda: len(got_ours) >= 2 and len(got_obs) >= 2)
        ours.sendTextMessage(json.dumps({"id": "a", "do": "bloom.show", "bloom": "BRB"}))
        # Our app gets the answer and the event in our words; the OBS app hears it in OBS words.
        assert _wait(app, lambda: any(m.get("event") == "bloom.shown" for m in got_ours))
        assert _wait(app, lambda: any(m.get("op") == 5 and m["d"]["eventType"] == "CurrentProgramSceneChanged"
                                      for m in got_obs))
        assert next(m for m in got_ours if m.get("id") == "a")["ok"] is True
        # With compatibility mode off, new OBS-style connections are turned away.
        server.obs_door = False
        late, closed = QWebSocket(), []
        late.disconnected.connect(lambda: closed.append(late.closeCode()))
        late.open(QUrl(f"ws://127.0.0.1:{server.port}"))
        assert _wait(app, lambda: closed)
        assert len(server._natives()) == 1
    finally:
        ours.close()
        obs.close()
        _wait(app, lambda: not server.sessions, 2.0)
        server.stop()


def test_plugins_add_actions(monkeypatch):
    from sprigcast.control import native

    monkeypatch.setattr(native, "_PLUGIN_ACTIONS", {})
    native.register_action("confetti.burst", "Throw confetti.", {"amount": "?how much"},
                           lambda api, data: {"blooms": len(api.col.scenes), "amount": data.get("amount", 1)})
    api, _ = _api()
    assert _ok(api, "confetti.burst", amount=3) == {"blooms": 6, "amount": 3}
    assert any(a["do"] == "confetti.burst" for a in _ok(api, "app.actions")["actions"])
    with pytest.raises(ValueError):
        native.register_action("nodot", "x", {}, lambda api, data: None)


def test_step_lists_wait_between_actions():
    from sprigcast.control.protocol import Sleep

    api, host = _api()
    session = NativeSession(api=api)
    list(session.receive(json.dumps({"events": "none"})))
    steps = list(session.receive(json.dumps({"id": "s", "steps": [
        {"do": "item.hide", "bloom": "Chatting", "item": "Alert"},
        {"wait": 5000},
        {"do": "item.show", "bloom": "Chatting", "item": "Alert"},
    ]})))
    assert steps[0] == Sleep(5.0)
    done = json.loads(steps[1])
    assert done["id"] == "s" and done["ok"] and [r["ok"] for r in done["result"]["steps"]] == [True, True, True]
    assert host.collection.scene("chat-h").items[2].visible
    # Stops at the first failure unless told not to.
    [stopped] = [json.loads(m) for m in session.receive(json.dumps({"steps": [
        {"do": "bloom.show", "bloom": "Nope"}, {"do": "bloom.show", "bloom": "BRB"}]}))]
    assert not stopped["ok"] and len(stopped["result"]["steps"]) == 1
    assert host.collection.active_scenes["horizontal"] == "chat-h"
    [bad] = [json.loads(m) for m in session.receive(json.dumps({"steps": [{"wait": 11 * 60 * 1000}]}))]
    assert bad["error"]["code"] == "bad_request"


def test_items_move_and_reorder():
    api, host = _api()
    col = host.collection
    out = _ok(api, "item.place", bloom="Chatting", item="Alert", shape="vertical", x=10, y=20, scale=0.5)
    assert out["items"] == [{"x": 10.0, "y": 20.0, "scale": 0.5, "rotation": 0.0}]
    assert col.scene("chat-h").items[2].x == 0  # the other shape stays
    _ok(api, "item.place", bloom="Chatting", item="Alert", shape="vertical", dx=5, dy=-5)
    assert (col.scene("chat-v").items[2].x, col.scene("chat-v").items[2].y) == (15.0, 15.0)
    assert _fails(api, "item.place", bloom="Chatting", item="Alert") == "bad_request"
    _ok(api, "item.order", bloom="Chatting", item="Alert", to="bottom")
    assert col.scene("chat-h").items[0].source == "alert" and col.scene("chat-v").items[0].source == "alert"
    _ok(api, "item.order", bloom="Chatting", item="Alert", to="up", shape="horizontal")
    assert col.scene("chat-h").items[1].source == "alert" and col.scene("chat-v").items[0].source == "alert"
    assert _fails(api, "item.order", bloom="Chatting", item="Alert", to="sideways") == "bad_request"


def test_screenshots_per_shape():
    api, host = _api()
    shots = _ok(api, "screenshot.take")["shots"]
    assert [s["shape"] for s in shots] == ["horizontal", "vertical"] and all("path" in s for s in shots)
    small = _ok(api, "screenshot.take", shape="vertical", width=320, save=False, data=True)["shots"]
    assert small == [{"shape": "vertical", "width": 320, "height": 1080, "png": "iVBOR",
                      "bloom": "Chatting", "bloomId": "chat-v"}]  # which bloom the picture shows
    assert host.shots[-1] == (["vertical"], 320, False, True)
    api.col.active_scenes.pop("vertical")  # nothing on air there: null, never the text "None"
    empty = _ok(api, "screenshot.take", shape="vertical", save=False, data=True)["shots"][0]
    assert empty["bloom"] is None and empty["bloomId"] is None
    api.col.active_scenes["vertical"] = "chat-v"
    assert _fails(api, "screenshot.take", save=False) == "bad_request"
    assert _fails(api, "screenshot.take", width=4) == "bad_request"
    assert _fails(api, "screenshot.take", shape="square") == "bad_request"
    host.screenshot = lambda *a: []
    assert _fails(api, "screenshot.take") == "not_allowed"


def test_screenshot_grabs_the_next_frame(tmp_path):
    _qt()
    from sprigcast.app import screenshot

    class Engine:
        def native_shot(self, canvas_id):  # only this canvas is drawing
            return (bytes([0, 200, 0, 255]) * 8, 4, 2) if canvas_id == "horizontal" else None

    engine = Engine()
    shots = screenshot.take(engine, ["horizontal", "vertical"], tmp_path, width=None, as_data=True)
    assert len(shots) == 1 and shots[0]["shape"] == "horizontal" and (shots[0]["width"], shots[0]["height"]) == (4, 2)
    saved = Path(shots[0]["path"])
    assert saved.parent.parent == tmp_path and saved.suffix == ".png" and saved.exists()  # a folder per day
    assert shots[0]["png"].startswith("iVBOR")  # PNG magic, base64
    when = datetime(2026, 11, 14, 9, 40, 0)
    first = screenshot.path_for(tmp_path, "vertical", when)
    first.write_bytes(b"")
    assert screenshot.path_for(tmp_path, "vertical", when).name == "screenshot vertical 2026-11-14 09-40-00 (2).png"


def test_media_controls_and_events():
    from sprigcast.core.scene import SourceConfig

    api, host = _api()
    host.collection.sources.append(SourceConfig(id="m1", kind="media", name="Intro", settings={"path": "intro.mp4"}))
    host.collection.sources.append(SourceConfig(id="m2", kind="media", name="Music", settings={"path": "song.mp3"}))
    assert _ok(api, "media.status", media="Intro")["state"] == "unloaded"
    assert _fails(api, "media.play", media="Intro") == "not_allowed"  # its bloom was never on screen
    host.media["m1"] = {"state": "playing", "position": 1.0, "duration": 10.0, "video": True}
    host.media["m2"] = {"state": "stopped", "position": 0.0, "duration": 180.0, "video": False}
    api.changes()
    assert _ok(api, "media.pause", media="Intro")["state"] == "paused"
    assert ("media.changed", {"media": "Intro", "id": "m1", "file": "intro.mp4", "loop": False, "state": "paused",
                              "position": 1.0, "duration": 10.0, "video": True}) in api.changes()
    assert _ok(api, "media.toggle", media="m1")["state"] == "playing"
    assert _ok(api, "media.seek", media="Intro", change=2.5)["position"] == 3.5
    assert _ok(api, "media.seek", media="Intro", seconds=-4)["position"] == 0.0
    assert _fails(api, "media.seek", media="Intro") == "bad_request"
    assert _ok(api, "media.restart", media="Music")["state"] == "playing"
    assert _ok(api, "media.stop", media="Music")["state"] == "stopped"
    assert _ok(api, "media.loop", media="Music")["loop"] is True and "sources" in host.commits
    assert [m["media"] for m in _ok(api, "media.list")["media"]] == ["Intro", "Music"]
    assert _fails(api, "media.play", media="Cam") == "not_allowed"  # a camera isn't media
    assert _ok(api, "sound.mute", sound="Music")["muted"] is True  # media sound is in the Sound card


def test_media_set_changes_how_a_sound_file_plays():
    """(user 2026-12-20 "make sure api is up to date") the sound file window's Plays, Back On Air, fades and a
    playlist's Crossfade and Loop the List, from an app."""
    from sprigcast.core.scene import SourceConfig

    api, host = _api()
    songs = ["a.mp3", "b.mp3"]
    host.collection.sources.append(SourceConfig(id="m1", kind="media", name="Lofi",
                                                settings={"path": "a.mp3", "playlist": songs}))
    host.collection.sources.append(SourceConfig(id="m2", kind="media", name="Intro", settings={"path": "intro.mp4"}))
    host.collection.sources.append(SourceConfig(id="m3", kind="media", name="Ding", settings={"path": "ding.wav"}))
    got = _ok(api, "media.status", media="Lofi")
    assert got["crossfade"] == 0.0 and got["loopList"] is True and got["plays"] == "bloom"
    assert got["backOnAir"] == "restart" and got["fadeIn"] == 0.0
    got = _ok(api, "media.set", media="Lofi", crossfade=4, plays="open", backOnAir="resume", fadeIn=1.5,
              fadeOut=99, loopList=False)
    assert (got["crossfade"], got["plays"], got["backOnAir"], got["fadeIn"], got["fadeOut"], got["loopList"]) == \
        (4.0, "open", "resume", 1.5, 10.0, False)
    settings = next(s for s in host.collection.sources if s.id == "m1").settings
    assert settings["crossfade_s"] == 4.0 and settings["play_on_start"] is True and "sources" in host.commits
    assert _fails(api, "media.set", media="Intro", fadeIn=1) == "bad_request"  # a video
    assert _fails(api, "media.set", media="Ding", crossfade=3) == "bad_request"  # no playlist
    assert _fails(api, "media.set", media="Ding", plays="later") == "bad_request"
    assert "crossfade" not in _ok(api, "media.status", media="Ding")


def test_app_info_lists_only_the_shapes_that_are_on():
    api, _ = _api()
    api.col.canvas("vertical").enabled = False
    assert _ok(api, "app.info")["shapes"] == ["horizontal"]


def test_camera_on_off_and_event():
    from sprigcast.control.native import NativeApi

    host = FakeHost(_collection())
    host.cam = False
    host.camera_on = lambda: host.cam

    def set_camera(on):
        host.cam = on

    host.set_camera = set_camera
    api = NativeApi(host)
    api.changes()
    assert api.run("camera.set", {}) == {"on": True}
    assert ("camera.changed", {"on": True}) in api.changes()
    assert api.run("camera.status", {}) == {"on": True}
    assert api.run("camera.set", {"on": False}) == {"on": False}


def test_the_half_second_watch_writes_settings_out_only_after_a_change(monkeypatch):
    """PC heavy run 2026-11-17: every source's settings written out as JSON on each look held Python's lock
    13 ms at a time. The watch now reuses them unless something was edited or asked (or every 3 s)."""
    from sprigcast.app import control_server
    from sprigcast.control import native as native_mod

    dumps = []
    real = native_mod.json.dumps
    monkeypatch.setattr(native_mod.json, "dumps", lambda *a, **k: dumps.append(1) or real(*a, **k))

    class Api:
        def __init__(self):
            self.calls = []

        def changes(self, full=True):
            self.calls.append(full)
            return []

    server = control_server.ControlServer.__new__(control_server.ControlServer)
    server.native, server._notify_queued, server._edited = Api(), False, True
    server._obs, server._natives = (lambda: []), (lambda: [object()])
    server.notify(full=False)  # edited since the last look: a full one
    for _ in range(control_server.FULL_EVERY - 1):
        server.notify(full=False)
    server.notify(full=False)  # every FULL_EVERY watches: a full one anyway
    server._edited = True
    server.notify(full=False)
    assert server.native.calls == [True] + [False] * (control_server.FULL_EVERY - 1) + [True, True]


def test_only_asking_never_starts_a_full_look():
    """PC native run 2026-11-17: an app reconnecting 23 times a minute to ask a status started a full look (every
    source's settings as JSON on the window's thread) each time; only a message that may change something does."""
    from sprigcast.app import control_server
    from sprigcast.control.native import may_change

    assert not may_change({"do": "record.status"}) and not may_change({"do": "sources.list"})
    assert not may_change({"auth": "x"}) and not may_change({"events": "all"})
    assert may_change({"do": "record.start"}) and may_change({"do": "item.hide", "item": "Cam"})
    assert not may_change({"steps": [{"do": "stream.status"}, {"wait": 10}]})
    assert may_change({"steps": [{"do": "stream.status"}, {"do": "bloom.show", "bloom": "BRB"}]})

    class Socket:
        def __init__(self):
            self.sent = []

        def sendTextMessage(self, text):
            self.sent.append(text)

    server = control_server.ControlServer.__new__(control_server.ControlServer)
    server._notify_queued, server._edited = False, False
    looks = []
    server.soon = lambda: looks.append(1)
    socket = Socket()
    session = NativeSession(api=NativeApi(FakeHost(_collection())))
    server.sessions = {socket: session}
    server._received(socket, json.dumps({"events": "all"}))
    server._received(socket, json.dumps({"do": "record.status", "id": 1}))
    assert socket.sent and looks == []
    server._received(socket, json.dumps({"do": "record.start", "id": 2}))
    assert looks


def test_sound_changes_are_logged_with_the_asking_app(caplog):
    """PC, 2026-11-20: 38 pages went silent and the log couldn't say which connected app did it."""
    import logging

    from sprigcast.control.who import asking

    api, _host = _api()
    with caplog.at_level(logging.INFO, logger="sprigcast.control"), asking("StreamBridge (a SprigCast API app)"):
        _ok(api, "sound.mute", sound="Mic")
        _ok(api, "source.set", source="Alert", settings={"color": "#00ff00ff"})  # not a sound setting: no line
    lines = [r.getMessage() for r in caplog.records if "sound:" in r.getMessage()]
    assert lines == ["control: StreamBridge (a SprigCast API app) changed Mic (mic) sound: muted None -> True"]


def test_the_asking_app_is_named_never_by_its_key():
    from types import SimpleNamespace

    pytest.importorskip("PySide6.QtWebSockets")
    from sprigcast.app import control_server

    server = control_server.ControlServer.__new__(control_server.ControlServer)
    server.pairing = SimpleNamespace(devices=[SimpleNamespace(name="StreamBridge", key="sc_secret")])
    paired, other = object(), object()
    local = object()
    server.local_key = "sc_local"
    server.sessions = {paired: NativeSession(api=None, key="sc_secret"), other: NativeSession(api=None),
                       local: NativeSession(api=None, key="sc_local")}
    assert server._who(paired) == "StreamBridge (a SprigCast API app)"
    assert server._who(local) == "a SprigCast API app with this PC's key"
    assert server._who(other) == "a SprigCast API app"


def test_an_app_that_says_its_name_in_its_greeting_is_named_in_the_log():
    """StreamBridge 2026-11-21 sent {"events", "name", "auth"} and the log still called it nameless: "name" was
    only read when pairing."""
    from types import SimpleNamespace

    pytest.importorskip("PySide6.QtWebSockets")
    from sprigcast.app import control_server

    api, _host = _api()
    session = NativeSession(api=api)
    list(session.receive(json.dumps({"events": "none", "name": "  StreamBridge\n" + "x" * 80})))
    assert session.welcomed and session.name.startswith("StreamBridge") and len(session.name) == 40
    session.name = "StreamBridge"
    quiet = NativeSession(api=api)
    list(quiet.receive(json.dumps({"events": "none", "name": 7})))  # not text: no name, still welcomed
    assert quiet.welcomed and quiet.name == ""
    server = control_server.ControlServer.__new__(control_server.ControlServer)
    server.pairing = SimpleNamespace(devices=[SimpleNamespace(name="Bridge PC", key="sc_secret")])
    server.local_key = "sc_local"
    a, b, c, d = object(), object(), object(), object()
    server.sessions = {a: session, b: quiet, c: NativeSession(api=api, key="sc_secret", name="StreamBridge"),
                       d: NativeSession(api=api, key="sc_local", name="StreamBridge")}
    assert server._who(a) == "'StreamBridge' (a SprigCast API app, by its own word)"
    assert server._who(b) == "a SprigCast API app"
    assert server._who(c) == "Bridge PC (a SprigCast API app)"  # paired: the name it was given here
    assert server._who(d) == "'StreamBridge' (a SprigCast API app with this PC's key)"


def test_a_full_look_writes_out_only_the_settings_that_changed(monkeypatch):
    """Writing every source's settings out as JSON on each look held the window 603 ms on the PC mid-stream
    (2026-11-21, a frame 125 ms late): only what differs from the last look is written out now."""
    from sprigcast.control import native

    api, host = _api()
    api.changes()
    written = []
    real = native.json.dumps
    monkeypatch.setattr(native.json, "dumps", lambda *a, **k: (written.append(a[0]), real(*a, **k))[1])
    assert api.changes() == [] and written == []
    mic = host.collection.source("mic")
    mic.settings.setdefault("nested", {})["deep"] = [1, 2]  # changed in place, deep inside
    api.changes()
    written.clear()
    mic.settings["nested"]["deep"].append(3)
    assert [name for name, _ in api.changes()] == ["source.changed"]
    assert written == [mic.settings]
    written.clear()
    assert api.changes() == [] and written == []
    host.collection.sources.remove(mic)  # a source gone: nothing of it is kept
    api.changes()
    assert "mic" not in api._written


def test_item_found_in_each_shape_on_its_own():
    """Stream Deck's Show or hide changed only the vertical canvas: there the item sat in the bloom itself, while
    the horizontal bloom held it inside its sprig. Each shape is now looked at on its own."""
    api, host = _api()
    col = host.collection
    chat_h = col.scene("chat-h")
    chat_h.items = [i for i in chat_h.items if i.source != "cam"]  # horizontal: Cam only inside the Frame sprig
    assert _ok(api, "item.toggle", bloom="Chatting", item="Cam") == {"visible": False}
    assert not col.scene("p-frame").items[0].visible and not col.scene("chat-v").items[0].visible
    assert _ok(api, "item.status", bloom="Chatting", item="Cam") == {"visible": False}
    _ok(api, "item.show", bloom="Chatting", item="Cam", shape="horizontal")
    assert col.scene("p-frame").items[0].visible and not col.scene("chat-v").items[0].visible
    # Shown in one shape only: a toggle hides it everywhere (shown anywhere counts as shown).
    assert _ok(api, "item.status", bloom="Chatting", item="Cam") == {"visible": True}
    assert _ok(api, "item.toggle", bloom="Chatting", item="Cam") == {"visible": False}
    assert not col.scene("p-frame").items[0].visible and not col.scene("chat-v").items[0].visible


def test_source_set_refuses_values_of_the_wrong_kind():
    """A color set to nothing, or a list where text goes, was answered ok and the source then failed every time
    it was drawn (sim PC 2026-11-28)."""
    from sprigcast.control.native import ApiError, _checked_settings

    for kind, bad in (("color", {"color": None}), ("color", {"color": 5}), ("color", {"color": "red"}),
                      ("color", {"width": "wide"}), ("color", {"height": 0}), ("media", {"loop": "yes"}),
                      ("media", {"path": []}), ("text", {"text": None})):
        with pytest.raises(ApiError) as caught:
            _checked_settings(None, kind, bad)
        assert caught.value.code == "bad_request", (kind, bad)
    assert _checked_settings(None, "color", {"color": "#336699", "width": 640}) == {"color": "#336699", "width": 640}
    assert _checked_settings(None, "media", {"loop": True, "path": "a.mp4"}) == {"loop": True, "path": "a.mp4"}


def test_a_saved_color_that_is_not_one_draws_black():
    from sprigcast.sources.color import ColorSource

    source = ColorSource("color-1", {"color": None, "width": None})
    assert source.size == (1920, 1080)
    assert source.video_frame()[0, 0].tolist() == [0, 0, 0, 255]


def test_plugins_simulate_finds_the_running_leaf_through_the_host():
    """Dew, 0.6 test build 1: every leaf "wasn't showing" (the host has no engine; it hands out running sources)."""
    api, host = _api()
    shown = []

    class Running:
        def simulate(self, simulation):
            shown.append(simulation)
            return simulation == "twitch:follow"

    host.source_instance = lambda source_id: Running() if source_id == "cam" else None
    assert _ok(api, "plugins.simulate", source="cam", simulation="twitch:follow") == {"shown": "twitch:follow"}
    assert shown == ["twitch:follow"]
    assert _fails(api, "plugins.simulate", source="cam", simulation="kick:host") == "bad_request"
    assert _fails(api, "plugins.simulate", source="nope", simulation="twitch:follow") == "not_found"
    # Listed but can't show now (Dew, build 12: Pond Cast while another Preview shows): busy, not "has none"
    api.plugins_simulations = lambda data: {"simulations": [{"id": "twitch:fight", "label": "A fight",
                                                             "platform": "twitch"}]}
    assert _fails(api, "plugins.simulate", source="cam", simulation="twitch:fight") == "busy"
    assert _fails(api, "plugins.simulate", source="cam", simulation="kick:host") == "bad_request"
    # Asleep: running but on no bloom on screen, so nobody sees the Preview (Dew, build 13: Pond Cast said "shown")
    sleeper = Running()
    sleeper.asleep = True
    host.source_instance = lambda source_id: sleeper
    with pytest.raises(ApiError) as info:
        api.run("plugins.simulate", {"source": "cam", "simulation": "twitch:follow"})
    assert info.value.code == "not_allowed" and info.value.extra.get("reason") == "not_on_screen"


def test_a_sound_goes_in_and_out_of_the_vod_safe_mix():
    """User 2026-12-08 (Game Awards): one key takes the show's music off places set to VOD-safe sound (YouTube) while
    Twitch keeps it. sound.vodSafe flips the sound's VOD-safe switch (no on: toggle); place.set audio picks it."""
    from sprigcast.audio.mixer import source_tracks

    api, host = _api()
    col = host.collection
    mic = col.source("mic")
    assert "vod" in source_tracks(mic)
    _ok(api, "sound.vodSafe", sound="Mic")
    assert mic.settings["vod"] is False and "vod" not in source_tracks(mic) and "stream" in source_tracks(mic)
    _ok(api, "sound.vodSafe", sound="Mic", on=True)
    assert "vod" in source_tracks(mic)


def test_music_mode_and_leaf_transitions_can_be_set(tmp_path):
    """Dew, 0.6 build 7: Music Mode (M1) and a leaf's Show / Hide transitions had no switch anywhere, not even in
    the Control API, so testers couldn't try them."""
    api, host = _api()
    assert api.run("sound.musicMode", {"sound": "Mic", "on": True}) == {"on": True}
    mic = next(s for s in host.collection.sources if s.name == "Mic")
    assert mic.settings["music_mode"] is True
    assert next(s for s in api.run("sounds.list", {})["sounds"] if s["name"] == "Mic")["musicMode"] is True
    out = api.run("item.transition", {"item": "Cam", "bloom": "Chatting", "onShow": {"kind": "fade", "ms": 500}})
    assert out["onShow"] == {"kind": "fade", "direction": "left", "ms": 500} and out["onHide"]["kind"] == "none"
    items = [i for sc in host.collection.scenes if sc.id in ("chat-h", "chat-v") for i in sc.items if i.source == "cam"]
    assert all(i.show_transition.kind == "fade" and i.show_transition.duration_ms == 500 for i in items)
    out = api.run("item.transition", {"item": "Cam", "bloom": "Chatting", "onHide": {"kind": "slide", "direction": "up"}})
    assert out["onShow"]["kind"] == "fade" and out["onHide"] == {"kind": "slide", "direction": "up", "ms": 300}
    with pytest.raises(ApiError):
        api.run("item.transition", {"item": "Cam", "bloom": "Chatting", "onShow": {"kind": "spin"}})
    with pytest.raises(ApiError):
        api.run("item.transition", {"item": "Cam", "bloom": "Chatting"})


def test_an_event_sent_from_another_thread_goes_out_on_the_window_thread():
    """The user's build 17 log (2026-12-17): Break & End Guard's ad timer sent from a worker thread ("QSocketNotifier
    ... from another thread") and the Stream Deck dropped about 20 s after each ad."""
    import threading

    from PySide6.QtCore import QThread

    app = _qt()
    from sprigcast.app.control_server import ControlServer
    from sprigcast.control.api import ControlApi

    host = FakeHost(_collection())
    server = ControlServer(ControlApi(host), native=NativeApi(host))
    heard = []
    server.listen(lambda name, data: heard.append((name, QThread.currentThread() is app.thread())))
    worker = threading.Thread(target=server.native_broadcast, args=("ad.ended", {"seconds": 30}))
    worker.start()
    worker.join()
    assert _wait(app, lambda: heard)
    assert heard == [("ad.ended", True)]


def test_chat_send_can_answer_in_one_youtube_streams_chat(monkeypatch):
    """A channel live twice on YouTube (horizontal and vertical) has a chat for each: room picks one."""
    from sprigcast import chat_bot

    api, _host = _api()
    said = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places, as_bot=True, what="": said.append(places))
    monkeypatch.setattr(chat_bot, "can_say", lambda place: True)
    assert _ok(api, "chat.send", text="hi", platform="youtube", room="BBBBBBBBBBB")["sent"] == ["youtube@BBBBBBBBBBB"]
    assert _ok(api, "chat.send", text="hi", platform="youtube")["sent"] == ["youtube"]
    assert _fails(api, "chat.send", text="hi", platform="twitch", room="BBBBBBBBBBB") == "bad_request"
    assert said == [("youtube@BBBBBBBBBBB",), ("youtube",)]


def test_chat_send_says_only_where_the_line_can_go(monkeypatch, caplog):
    """Phone live try 2027-01-01: with no chat connected chat.send said sent on all three, the phone cleared its box and
    nothing went out. Now only the places with a chat get it, and none is an error the phone shows."""
    from sprigcast import chat_bot

    api, _host = _api()
    said = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places, as_bot=True, what="": said.append(places))
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "sloth" if platform == "twitch" else "")
    monkeypatch.setattr(chat_bot, "youtube_rooms", lambda: [])
    assert _ok(api, "chat.send", text="hi")["sent"] == ["twitch"]
    assert said == [("twitch",)]
    with caplog.at_level(logging.INFO, logger="sprigcast.control.native"):
        assert _fails(api, "chat.send", text="hi", platform="kick") == "not_allowed"
    assert "a chat line wasn't sent: no chat connected for kick" in caplog.text and "hi" not in caplog.text.split("for kick")[1]
    assert said == [("twitch",)]


def test_record_saved_names_the_files_left_on_disk(tmp_path):
    """Dew, build 12: record.stop named the .mkv, but Save as MP4 left only the .mp4s; record.saved names those."""
    pytest.importorskip("PySide6.QtWidgets")
    from sprigcast.app.main_window import MainWindow

    sent = []

    class Control:
        def native_broadcast(self, name, data):
            sent.append((name, data))

    class Window:
        control = Control()

    mkvs = [tmp_path / "a horizontal.mkv", tmp_path / "a vertical.mkv"]
    made = [p.with_suffix(".mp4") for p in mkvs]
    for p in made:
        p.write_bytes(b"x")  # the .mkvs were deleted after repotting
    MainWindow._recording_saved(Window(), mkvs, made)
    assert sent == [("record.saved", {"files": [str(p) for p in made]})]


def test_a_media_leaf_takes_file_as_its_path_and_unknown_settings_are_named():
    """Dew, build 12: source.new media {"file": ...} made a leaf with an empty path that played nothing."""
    api, _host = _api()
    out = _ok(api, "source.new", name="Intro", kind="media", settings={"file": "C:/intro.mp4", "lop": True})
    assert out["settings"]["path"] == "C:/intro.mp4" and "file" not in out["settings"]
    assert out["unknown"] == ["lop"]  # kept, but named: a misspelling of loop
    again = _ok(api, "source.set", source="Intro", settings={"file": "C:/outro.mp4"})
    assert again["settings"]["path"] == "C:/outro.mp4" and "unknown" not in again
    assert "unknown" not in _ok(api, "source.new", name="Page", kind="browser",
                                settings={"url": "https://example.com", "sound": "off"})
    shared = _ok(api, "source.set", source="Intro", settings={"muted": True, "volume_db": -6.0, "monitor_db": -3.0})
    assert "unknown" not in shared  # Dew, build 13: a leaf's sound settings are real for any kind


def test_item_add_to_a_bloom_skips_its_group_and_plugin_sprigs():
    """Dew, build 13: item.add {bloom} put a video in the bloom's top sprig, a chat group cropped to a thin strip."""
    api, host = _api()
    col = host.collection
    bloom = Scene(id="tp", name="T Plugins", canvas=col.scenes[0].canvas, kind="show")
    chat = Scene(id="grp", name="Chat Group", canvas=bloom.canvas, kind="part")
    col.scenes += [bloom, chat]
    col.sources.append(SourceConfig(id="grp-src", kind=PART_KIND, name="Chat Group",
                                    settings={"scene": "grp", HUG: [0, 900, 0, 0], HUG_THING: True}))
    bloom.items.append(SceneItem(source="grp-src", crop=(0, 900, 0, 0)))
    _ok(api, "source.new", name="Clip", kind="media", settings={"path": "C:/clip.mp4"})
    out = _ok(api, "item.add", source="Clip", bloom="T Plugins")
    holder = next(s for s in col.scenes if any(i.source == next(c.id for c in col.sources if c.name == "Clip") for i in s.items))
    assert holder.id != "grp" and holder.name == "T Plugins", out
    assert col.source(bloom.items[0].source).settings["scene"] == holder.id  # under the group, not over it
    assert len(bloom.items) == 2
    again = _ok(api, "item.add", source="Clip", bloom="T Plugins")  # the bloom's own sprig now: no third one
    assert len(bloom.items) == 2, again


def test_a_request_that_holds_the_window_is_said_with_the_app(caplog):
    """(Dew, build 17) A source.set held a switch to Main 396 ms and the log couldn't say which app sent it."""
    import logging
    from types import SimpleNamespace

    pytest.importorskip("PySide6.QtWebSockets")
    from sprigcast.app import control_server

    server = control_server.ControlServer.__new__(control_server.ControlServer)
    server.pairing = SimpleNamespace(devices=[SimpleNamespace(name="StreamBridge", key="sc_secret")])
    server.local_key = ""
    socket = object()
    session = NativeSession(api=None, key="sc_secret")
    session.asked = ["source.set"]
    server.sessions = {socket: session}
    with caplog.at_level(logging.INFO, logger="sprigcast.app.control_server"):
        server._say_slow(socket, session, 396.0)
        server._say_slow(socket, session, 400.0)  # once a minute per app
    said = [r.getMessage() for r in caplog.records]
    assert said == ["control: StreamBridge (a SprigCast API app) asked source.set and held the window 396 ms"]
    assert "sc_secret" not in caplog.text


def test_a_plugins_change_through_the_api_is_said_by_the_plugin(caplog, monkeypatch):
    """(Dew, build 17) The 396 ms source.set in a switch to Main came from Video Requests' own player address, not an
    app: the line names the plugin and never says an app asked."""
    import logging
    import os

    pytest.importorskip("PySide6.QtWebSockets")
    from sprigcast.app import control_server

    monkeypatch.setattr(control_server, "_SLOW_INSIDE_SAID", {})
    host = control_server.WindowHost.__new__(control_server.WindowHost)
    ticks = iter([0.0, 0.396])
    monkeypatch.setattr(control_server.time, "perf_counter", lambda: next(ticks))
    monkeypatch.setattr(host, "_commit", lambda what: None)
    code = compile("def _keep_player(host):\n    host.commit('sources')\n",
                   os.path.join("sprigcast", "store", "video_requests.py"), "exec")
    space: dict = {}
    exec(code, space)
    with caplog.at_level(logging.INFO, logger="sprigcast.app.control_server"):
        space["_keep_player"](host)
    said = [r.getMessage() for r in caplog.records]
    assert said == ["control: plugin video_requests (_keep_player) changed sources through the API and held the "
                    "window 396 ms"]
    assert "app" not in said[0].replace("_keep_player", "")


def test_the_recording_note_names_the_mp4_once_the_mkv_is_gone(tmp_path, caplog):
    """Dew, build 18: after "save as MP4", Recording Saved named horizontal.mkv, the file that was deleted."""
    import logging

    pytest.importorskip("PySide6.QtWidgets")
    from sprigcast.app.main_window import MainWindow

    notes = []

    class Window:
        last_recording = None

        def _saved_note(self, title, folder=None, **more):
            notes.append((title, more["file"], more["detail"]))

    caplog.set_level(logging.INFO, logger="sprigcast.app.main_window")
    mkvs = [tmp_path / "a horizontal.mkv", tmp_path / "a vertical.mkv"]
    made = [p.with_suffix(".mp4") for p in mkvs]
    for p in made:
        p.write_bytes(b"x")
    w = Window()
    MainWindow._recording_note(w, mkvs, made)
    assert notes == [("Recording saved", made[0], "a horizontal.mp4, a vertical.mp4")]
    assert w.last_recording == made[0]  # the Record button's right-click opens a file that's there
    assert "the saved note names 2 file(s), 2 of them converted to MP4" in caplog.text
