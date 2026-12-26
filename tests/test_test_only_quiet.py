"""A Twitch Test Only stream is never live for viewers: plugins write nothing in chat, change no rewards and run no
ads for it (Dew 2026-12-23: Critter Catch posted 22 lines in the real chat, Break & End Guard asked for an ad)."""

from types import SimpleNamespace

import pytest

from sprigcast import chat_bot, plugin_hooks


@pytest.fixture(autouse=True)
def offline():
    plugin_hooks.output_changed("stream", None)
    yield
    plugin_hooks.output_changed("stream", None)


def test_live_for_viewers_follows_the_places():
    assert plugin_hooks.live_for_viewers() is None
    plugin_hooks.output_changed("stream", 5.0)
    assert plugin_hooks.live_for_viewers() == 5.0  # nobody said otherwise: live, as before
    assert plugin_hooks.viewers_changed(False) is None
    assert plugin_hooks.live_for_viewers() is None and plugin_hooks.output_since("stream") == 5.0
    assert plugin_hooks.viewers_changed(True) is False
    assert plugin_hooks.live_for_viewers() == 5.0
    plugin_hooks.viewers_changed(False)
    plugin_hooks.output_changed("stream", None)  # the stream ended: the next one starts as live again
    plugin_hooks.output_changed("stream", 9.0)
    assert plugin_hooks.live_for_viewers() == 9.0


def _place(output_id, test):
    return SimpleNamespace(type="stream", id=output_id, service="twitch", server="", bandwidth_test=test)


def _window(places, sending):
    from sprigcast.app.main_window import MainWindow

    window = SimpleNamespace(collection=SimpleNamespace(outputs=places),
                             streaming=SimpleNamespace(streamers=[(None, SimpleNamespace(output_id=i)) for i in sending]))
    return lambda: MainWindow._note_viewers(window), window


@pytest.mark.parametrize("tests, live", [((True,), False), ((True, False), True), ((False,), True)])
def test_the_window_tells_plugins_which_places_viewers_see(tests, live):
    places = [_place(f"p{n}", test) for n, test in enumerate(tests)]
    note, _ = _window(places, [p.id for p in places])
    plugin_hooks.output_changed("stream", 3.0)
    note()
    assert (plugin_hooks.live_for_viewers() is not None) is live


def test_adding_a_real_place_while_live_counts_and_dropping_it_does_not():
    test, real = _place("test", True), _place("real", False)
    note, window = _window([test, real], ["test"])
    plugin_hooks.output_changed("stream", 3.0)
    note()
    assert plugin_hooks.live_for_viewers() is None
    window.streaming.streamers.append((None, SimpleNamespace(output_id="real")))
    note()
    assert plugin_hooks.live_for_viewers() == 3.0
    window.streaming.streamers.pop()
    note()
    assert plugin_hooks.live_for_viewers() is None


def test_chat_lines_and_ads_wait_for_viewers(monkeypatch):
    from sprigcast import chat_sap, community, extension_link

    plugin_hooks.output_changed("stream", 3.0)
    plugin_hooks.viewers_changed(False)
    assert chat_bot._live_since() is None and chat_sap._live() is None
    assert community.session_redeems("twitch", "r") == []
    fed = []
    monkeypatch.setattr(extension_link.LINK, "auth", lambda: True)
    monkeypatch.setattr(extension_link.LINK, "send_setup", lambda *_a: None)  # the streamer's own page: live or not
    monkeypatch.setattr(extension_link.LINK, "tick", lambda *_a, **_k: fed.append(1))
    garden = SimpleNamespace(col=SimpleNamespace(sources=[]))
    extension_link.look(garden)
    assert fed == []  # the extension isn't fed
    plugin_hooks.viewers_changed(True)
    assert chat_bot._live_since() == 3.0 and chat_sap._live() == 3.0
    extension_link.look(garden)
    assert fed == [1]


def test_the_log_names_the_plugin_that_sent_a_line():
    from types import FunctionType

    from_plugin = FunctionType(send.__code__, {"__name__": "sprigcast.store.critter_catch", "chat_bot": chat_bot})
    assert from_plugin() == "critter_catch"
    assert send() == "chat bot"  # a test file isn't part of SprigCast
    # (Maple, 12-26: 8 lines said "engine") a plugin loaded from its file, called by the engine's tick
    from_file = FunctionType(send.__code__, {"__name__": "sprigcast_plugin_walker_arena", "chat_bot": chat_bot})
    engine = FunctionType(_tick.__code__, {"__name__": "sprigcast.render.engine", "from_file": from_file})
    assert engine() == "walker_arena"


def send():
    return chat_bot.sender_name()


def _tick():
    return from_file()  # noqa: F821 (given in the test's own globals)
