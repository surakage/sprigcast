"""The Stream Deck plugin (integrations/streamdeck) against the SprigCast API: every request a key sends works,
and answers with what the key reads to light up."""

import json
import re
from pathlib import Path

import pytest

from sprigcast.control import native
from sprigcast.control.native import EVENT_GROUPS, ApiError, NativeApi, NativeSession
from test_control_api import FakeHost, _collection

DECK = Path(__file__).resolve().parents[1] / "integrations" / "streamdeck" / "src"
PROTOCOL = Path(__file__).resolve().parents[1] / "docs" / "api" / "protocol.json"
PLUGIN_ACTIONS = {"deaths.add", "deaths.remove", "deaths.reset", "deaths.show", "deaths.get",  # Death count plugin
                  "timer.toggle", "timer.reset", "timer.add", "timer.get",  # Stream timer plugin
                  "replay.play",  # Instant replay plugin
                  "freeze.start", "freeze.stop", "freeze.toggle",  # Freeze plugin
                  "pngtuber.expression", "pngtuber.expressions", "pngtuber.next", "pngtuber.reset",  # PNGtuber
                  "countdown.toggle", "countdown.start", "countdown.pause", "countdown.reset", "countdown.add",
                  "countdown.get",  # Countdown plugin
                  "move.toggle",  # Move plugin (Show or hide key, Go there or come back)
                  "lights.set", "lights.color", "lights.list"}  # Tools > Lights, once a light is added (0.7)


def _api(wrapped=False):
    col = _collection()
    if wrapped:
        col.wrap_blooms()  # as every SprigCast collection is now: blooms hold sprigs only
    host = FakeHost(col)
    host.cam = False
    host.camera_on = lambda: host.cam
    host.set_camera = lambda on: setattr(host, "cam", on)
    return NativeApi(host), host


def _ok(api, name, /, **data):
    try:
        return api.run(name, data)
    except ApiError as exc:
        raise AssertionError(f"{name} failed: {exc.code} {exc.message}") from None


def test_every_action_the_plugin_sends_exists():
    api, _ = _api()
    # Store plugins' actions are there only while the plugin is added: the published protocol lists them all
    store = {a["name"] for a in json.loads(PROTOCOL.read_text(encoding="utf-8"))["actions"] if a.get("plugin")}
    known = {a["do"] for a in _ok(api, "app.actions")["actions"]} | PLUGIN_ACTIONS | store
    code = "".join(p.read_text(encoding="utf-8") for p in DECK.glob("*.js"))
    events = set(re.findall(r'event === "([a-z]+\.[a-zA-Z]+)"', code))
    files = {"api.json"}  # file names in the code, not actions
    features = set(re.findall(r'\.has\("([a-z]+\.[a-zA-Z0-9]+)"\)', code))  # app.info features, not actions
    assert features <= set(native.FEATURES), sorted(features - set(native.FEATURES))
    sent = set(re.findall(r'"([a-z]+\.[a-zA-Z]+)"', code)) - events - files - features
    assert len(sent) > 30 and sent <= known, sorted(sent - known)


def test_every_event_group_the_plugin_asks_for_exists():
    code = (DECK / "sprigcast.js").read_text(encoding="utf-8")
    wanted = re.search(r"EVENTS = \[([^\]]*)\]", code).group(1)
    groups = re.findall(r'"([a-z]+)"', wanted)
    assert groups and set(groups) <= set(EVENT_GROUPS), set(groups) - set(EVENT_GROUPS)


def test_catch_up_answers_what_the_keys_read():
    api, _ = _api()
    assert _ok(api, "bloom.current")["onAir"]["horizontal"]["name"] == "Chatting"
    mic = next(s for s in _ok(api, "sounds.list")["sounds"] if s["name"] == "Mic")
    assert mic["muted"] is False and mic["volumeDb"] == -6.0
    for name in ("stream.status", "record.status", "clips.status", "camera.status"):
        assert isinstance(_ok(api, name)["on"], bool), name
    assert {"garden", "gardens"} <= set(_ok(api, "gardens.list"))
    assert {"path", "paths"} <= set(_ok(api, "paths.list"))
    assert {"kind", "ms", "kinds"} <= set(_ok(api, "transition.get"))
    assert "media" in _ok(api, "media.list")
    assert {"name", "state", "states"} <= set(_ok(api, "sprigs.list")["sprigs"][0])


def test_keys_get_what_they_light_from():
    api, host = _api()
    _ok(api, "bloom.show", bloom="BRB", shape="horizontal")
    assert _ok(api, "sound.mute", sound="Mic")["muted"] is True
    assert _ok(api, "sound.volume", sound="Mic", change=-3)["volumeDb"] == -9.0
    assert _ok(api, "sound.volume", sound="Mic", db=-12)["volumeDb"] == -12.0
    assert _ok(api, "item.toggle", bloom="Chatting", item="Alert") == {"visible": False}
    assert _ok(api, "item.status", bloom="Chatting", item="Alert") == {"visible": False}
    _ok(api, "clips.set", on=True)
    assert host.clips is True
    _ok(api, "camera.set")
    assert host.cam is True and _ok(api, "camera.status")["on"] is True
    _ok(api, "transition.set", kind="cut")
    _ok(api, "transition.set", ms=500)
    _ok(api, "sprig.state", sprig="Frame", state="Quiet")
    assert host.collection.scene("p-frame").state == "Quiet"


def test_item_keys_reach_inside_a_blooms_own_sprig():
    """A key set to bloom Chatting, item Alert still works now Chatting holds a Chatting sprig."""
    api, host = _api(wrapped=True)
    col = host.collection
    assert all(col.part_of(col.source(i.source)) for i in col.scene("chat-h").items)  # sprigs only
    api.changes()
    assert _ok(api, "item.hide", bloom="Chatting", item="Alert") == {"visible": False}
    assert _ok(api, "item.status", bloom="Chatting", item="Alert") == {"visible": False}
    events = [data for name, data in api.changes() if name == "item.changed"]
    assert events and all(e["item"] == "Alert" and e["visible"] is False for e in events)
    assert all("Chatting" in e["blooms"] for e in events)  # so a key keyed by bloom lights up
    assert _ok(api, "item.toggle", bloom="Chatting", item="Alert") == {"visible": True}
    with pytest.raises(ApiError):
        api.run("item.toggle", {"bloom": "Chatting", "item": "Nope"})


def test_a_deck_session_hears_its_groups():
    api, host = _api()
    session = NativeSession(api)
    session.welcomed = True
    session._set_events(["bloom", "sound", "output", "item", "plugin", "media", "filter", "transition", "garden",
                         "path", "sprig"])
    for name in ("bloom.shown", "sound.changed", "stream.changed", "record.changed", "clips.changed",
                 "camera.changed", "item.changed", "media.changed", "filter.changed", "transition.changed",
                 "garden.changed", "path.changed", "sprig.state"):
        assert session.event(name, {}) is not None, name


def test_every_app_hears_sprigcast_closing():
    api, _ = _api()
    session = NativeSession(api)
    session._set_events("none")
    assert session.event("app.closing", {}) is None  # not welcomed yet
    session.welcomed = True
    assert session.event("app.closing", {}) == '{"event": "app.closing"}'
    assert session.event("bloom.shown", {}) is None


def test_api_json_lets_apps_on_this_pc_connect_by_themselves(tmp_path):
    """While the API runs, api.json holds its port and a key (the Stream Deck plugin reads it); gone when it stops."""
    import json as _json

    from test_control_api import _qt

    _qt()
    from sprigcast.app.control_server import ControlServer
    from sprigcast.control.api import ControlApi

    api, host = _api()
    server = ControlServer(ControlApi(host), native=api)
    server.info_path = tmp_path / "SprigCast" / "api.json"
    assert server.start(0, "leafy")
    try:
        info = _json.loads(server.info_path.read_text(encoding="utf-8"))
        # This PC's own key, never the password (PC test 2026-11-15: the password sat in plain text).
        assert info == {"app": "SprigCast", "port": server.port, "path": "/sprigcast", "password": server.local_key,
                        "pid": __import__("os").getpid()}  # the app itself, for the soak test (S1)
        assert server.local_key.startswith("sc_local_") and server.local_key in server.keys()
    finally:
        server.stop()
    assert not server.info_path.exists()


def test_the_place_key_gets_what_it_lights_from():
    """Place key: its list (id and name), each place's state while live, and the place.changed event."""
    from sprigcast.core.scene import Output
    from test_control_streambridge import PlacesHost

    col = _collection()
    col.outputs = [Output(id="out-1", type="stream", service="twitch", canvas="horizontal", enabled=True),
                   Output(id="out-2", type="stream", service="kick", canvas="vertical", enabled=True)]
    host = PlacesHost(col)
    api = NativeApi(host)
    listed = _ok(api, "places.list")["places"]
    assert [(p["id"], p["fullName"], p["shape"]) for p in listed] == [
        ("out-1", "Twitch (horizontal)", "horizontal"), ("out-2", "Kick (vertical)", "vertical")]
    host.live = {"seconds": 1.0}
    host.places = {"out-1": {"state": "live", "reconnects": 0}}
    now = {p["id"]: p for p in _ok(api, "stream.status")["places"]}
    assert (now["out-1"]["on"], now["out-1"]["state"]) == (True, "live") and now["out-2"]["on"] is False
    started = {p["id"]: p for p in _ok(api, "place.start", place="out-2")["places"]}
    assert started["out-2"]["on"] is True and started["out-2"]["state"] in ("live", "connecting")
    stopped = {p["id"]: p for p in _ok(api, "place.stop", place="out-2")["places"]}
    assert stopped["out-2"]["on"] is False
    api.changes()
    host.places["out-1"] = {"state": "reconnecting", "reconnects": 1, "reconnecting": True}
    events = [d for name, d in api.changes(False) if name == "place.changed"]
    assert [(e["place"], e["state"]) for e in events] == [("out-1", "reconnecting")]
    session = NativeSession(api, password="")
    session.events = {"output"}
    session.welcomed = True
    assert '"place": "out-1"' in session.event("place.changed", events[0])  # in the group the plugin asks for


def test_show_or_hide_lists_and_changes_leaves_inside_sprigs():
    """The Show or hide key's Item list walks items.list (bloom, then its sprigs) and a "Sprig › Leaf" pick
    sends {sprig, item, shape}: both answer as the plugin expects."""
    api, _ = _api(wrapped=True)
    top = _ok(api, "items.list", bloom="Chatting")["shapes"]
    own = [i for i in top["horizontal"] if i["sprig"] and i["name"] == "Chatting"]
    assert own  # the bloom's own sprig, named after it
    inside = _ok(api, "items.list", sprig="Chatting")["shapes"]["vertical"]
    assert {"Alert", "Frame", "Cam"} <= {i["name"] for i in inside} and any(i["sprig"] for i in inside)
    assert _ok(api, "item.toggle", sprig="Frame", item="Cam", shape="vertical") == {"visible": False}
    assert _ok(api, "item.status", sprig="Frame", item="Cam", shape="vertical") == {"visible": False}
    # Frame has one layout for both canvases here, so the vertical pick changed it everywhere.
    assert _ok(api, "item.toggle", sprig="Frame", item="Cam") == {"visible": True}


def test_a_monitor_key_sets_who_hears_a_sound_and_lights_up():
    """sound.monitor off / on / only (V1: Monitor Off / On / Only); sounds.list and sound.changed say it."""
    api, host = _api()
    api.changes()  # the first look
    assert next(s for s in _ok(api, "sounds.list")["sounds"] if s["name"] == "Mic")["monitor"] == "off"
    assert _ok(api, "sound.monitor", sound="Mic", mode="only")["monitor"] == "only"
    assert host.collection.source("mic").settings["monitor"] == "only"
    changed = [data for name, data in api.changes() if name == "sound.changed"]
    assert changed and changed[0]["name"] == "Mic" and changed[0]["monitor"] == "only"
    assert _ok(api, "sound.monitor", sound="Mic", mode="on")["monitor"] == "on"
    assert host.collection.source("mic").settings["monitor"] is True  # as SprigCast's own Sound card keeps it
    assert _ok(api, "sound.monitor", sound="Mic", mode="off")["monitor"] == "off"
    with pytest.raises(ApiError) as refused:
        api.run("sound.monitor", {"sound": "Mic", "mode": "loud"})
    assert refused.value.code == "bad_request"
    with pytest.raises(ApiError) as refused:
        api.run("sound.monitor", {"sound": "Desktop audio", "mode": "on"})  # it plays on your speakers already
    assert refused.value.code == "not_allowed"
    assert _ok(api, "sound.monitor", sound="Desktop audio", mode="off")["monitor"] == "off"


def test_an_optimize_key_opens_it_without_waiting_for_it():
    api, host = _api()
    with pytest.raises(ApiError):
        api.run("app.optimize", {})  # a SprigCast without it
    opened = []
    host.open_optimize = lambda: opened.append(1)
    assert _ok(api, "app.optimize") == {"opened": True} and opened == [1]
    host.open_optimize = lambda: "Stop streaming, recording and clips first."
    assert _ok(api, "app.optimize") == {"opened": False, "note": "Stop streaming, recording and clips first."}
    from sprigcast.control.native import event_group
    from sprigcast.control.spec import EVENTS

    assert event_group("optimize.finished") == "output" and "optimize.finished" in EVENTS


def test_an_update_key_answers_later_off_the_window_thread():
    from concurrent.futures import Future

    from sprigcast.control.native import Later

    api, host = _api()
    with pytest.raises(ApiError):
        api.run("app.checkUpdates", {})
    host.check_updates_later = lambda: Later(lambda: "1.0", lambda f: {"available": True, "version": f.result(),
                                                                       "current": "Beta 0.5"})
    with pytest.raises(ApiError) as refused:
        api.run("app.checkUpdates", {})  # as a step: it can't wait for the network there
    assert refused.value.code == "not_allowed"
    api.later_ok = True
    later = api.run("app.checkUpdates", {})
    assert isinstance(later, Later)
    done = Future()
    done.set_result(later.job())
    assert later.then(done) == {"available": True, "version": "1.0", "current": "Beta 0.5"}


def test_a_ducking_key_reads_and_hears_ducking():
    api, host = _api()
    api.changes()  # the first look
    assert _ok(api, "sounds.list")["ducking"] is False
    assert _ok(api, "sound.micFirst", on=True) == {"on": True}
    assert _ok(api, "sounds.list")["ducking"] is True
    assert ("sound.ducking", {"on": True}) in api.changes()
    assert not [e for e in api.changes() if e[0] == "sound.ducking"]  # said once
    from sprigcast.control.native import event_group

    assert event_group("sound.ducking") == "sound"
