"""A Phone leaf whose phone streams to the engine itself (sources/phone_stream.py): the engine's player shows it,
its sound goes through the engine, and the page closes. A phone still on WebRTC keeps the page."""

from __future__ import annotations

import pytest


class _Server:
    def __init__(self, port):
        self.port, self.sizes, self.live = port, [], True

    def stream_live(self, code):
        return self.live

    def stream_port(self, code):
        return self.port if code == "abc" else None

    def note_stream_size(self, code, size):
        self.sizes.append((code, size))


class _Player:
    closed = False

    def __init__(self, playing=True):
        self.device, self.decode, self.holds = None, None, []
        self.size = (590, 1280)

    def set_hold(self, on):
        self.holds.append(on)

    def set_decode(self, on):
        self.decode = on

    def set_device(self, fmt, choices):
        self.device = (fmt, choices)

    def info(self):
        return type("I", (), {"width": self.size[0], "height": self.size[1]})()

    def close(self):
        self.closed = True


class _Host:
    def __init__(self):
        self.opened, self.closed = [], []

    def open(self, sid, settings):
        self.opened.append(sid)

    def close(self, sid):
        self.closed.append(sid)


@pytest.fixture
def leaf(monkeypatch):
    from sprigcast import sprigcore
    from sprigcast.app import phone_camera
    from sprigcast.sources import browser

    monkeypatch.delenv("SPRIGCAST_NO_NATIVE_PHONE", raising=False)
    monkeypatch.setattr(sprigcore, "use_native_camera", lambda: True)
    monkeypatch.setattr(sprigcore, "MediaPlayer", _Player)
    host = _Host()
    monkeypatch.setattr(browser, "_host", host)
    srv = _Server(None)
    monkeypatch.setattr(phone_camera, "_server", srv)
    settings = {**browser.DEFAULTS, "phone": "abc", "url": "http://127.0.0.1:4467/view/abc", "width": 720,
                "height": 1280, "audio_to_mixer": True}
    return browser.BrowserSource("phone-1", settings), host, srv


def test_a_phone_on_the_page_keeps_it(leaf):
    source, host, _srv = leaf
    source.start()
    assert host.opened == ["phone-1"] and source.native_sound() is None and source.engine_layout is None


def test_a_phone_streaming_itself_goes_to_the_engine_and_the_page_closes(leaf):
    source, host, srv = leaf
    source.start()
    srv.port = 50123  # the phone POSTed /stream
    player = source.engine_player
    assert isinstance(player, _Player) and player.device[0] == "mpegts"
    assert player.device[1][0][0] == "tcp://127.0.0.1:50123" and player.decode is True
    assert host.closed == ["phone-1"]
    assert source.native_sound() is player and source.engine_layout == (720, 1280)
    source.engine_tick()
    source.engine_tick()  # told once, while it doesn't change
    assert srv.sizes == [("abc", (590, 1280))]
    source.wake()
    assert host.opened == ["phone-1"]  # no page opened again
    source.stop()
    assert player.closed


def test_the_switch_keeps_the_page(leaf, monkeypatch):
    monkeypatch.setenv("SPRIGCAST_NO_NATIVE_PHONE", "1")
    source, host, srv = leaf
    srv.port = 50123
    source.start()
    assert isinstance(source.engine_player, (str, type(None))) and host.opened == ["phone-1"]


def test_the_page_comes_back_when_the_phone_stops_streaming_itself(leaf):
    source, host, srv = leaf
    source.start()
    srv.port = 50123
    player = source.engine_player
    assert host.closed == ["phone-1"]
    srv.live = False  # nothing for 5 s (or an older app on another phone)
    assert not isinstance(source.engine_player, _Player)
    assert player.closed and host.opened == ["phone-1", "phone-1"] and source.native_sound() is None
    srv.live = True
    assert isinstance(source.engine_player, _Player) and host.closed == ["phone-1", "phone-1"]


def test_a_turned_phones_new_shape_waits_for_its_leaf_to_turn(leaf, monkeypatch):
    """(user 2026-12-10) the picture and its box change in one step: while the phone's pictures come in the new
    shape and the leaf hasn't turned yet, the engine holds the last picture; at most FIT_HOLD_S."""
    from sprigcast.sources import phone_stream

    source, _host, srv = leaf
    srv.port = 5555
    source.update({**source.settings, "width": 590, "height": 1280})
    source.start()
    player = source._phone_stream.player
    source.engine_tick()
    assert player.holds == []  # the same shape: nothing held
    player.size = (1280, 590)  # the phone turned: a keyframe in the new shape
    source.engine_tick()
    assert player.holds == [True]
    source.update({**source.settings, "width": 1280, "height": 590})  # the window turned the leaf
    source.engine_tick()
    assert player.holds == [True, False]
    clock = [100.0]
    monkeypatch.setattr(phone_stream.time, "monotonic", lambda: clock[0])
    player.size = (590, 1280)
    source.engine_tick()
    assert player.holds[-1] is True
    clock[0] += phone_stream.FIT_HOLD_S + 0.1  # the leaf never turns (a fixed shape set by hand meanwhile)
    source.engine_tick()
    assert player.holds[-1] is False
    source.update({**source.settings, "follow": False})
    source.engine_tick()
    assert player.holds[-1] is False
