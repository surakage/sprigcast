"""phone.streamKeys: the companion app gets the stream keys saved in SprigCast only after Send on the PC
(user 2026-12-10, "yes please as an option"), and only a paired device may ask."""

from types import SimpleNamespace

import pytest
from test_control_api import FakeHost, _collection, _qt

from sprigcast.control import native, spec
from sprigcast.control.native import FEATURES, ApiError, NativeApi
from sprigcast.core.scene import Output

KEYS = {"tw": "live_123_secret", "yt": "abcd-efgh", "kick": "sk_kick"}


class Host(FakeHost):
    def __init__(self, collection):
        super().__init__(collection)
        self.asked = []

    def ask_send_keys(self, device, answer):
        self.asked.append((device, answer))


@pytest.fixture
def api(monkeypatch):
    from sprigcast.output import keys

    col = _collection()
    col.outputs = [
        Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="tw"),
        Output(id="yt", type="stream", service="youtube", canvas="horizontal", key_ref="yt"),
        Output(id="kick", type="stream", service="kick", canvas="vertical", key_ref="kick",
               server="rtmps://kick.example/app/"),
        Output(id="tw2", type="stream", service="twitch", canvas="vertical", twitch_account=True),  # sign-in only
        Output(id="tt", type="stream", service="tiktok", canvas="vertical", key_ref="tt",
               server="rtmp://push.tiktok.example/live/"),
        Output(id="tt2", type="stream", service="tiktok", canvas="vertical", key_ref="tt"),  # no server URL saved
        Output(id="rec", type="recording", canvas="horizontal"),
    ]
    monkeypatch.setattr(keys, "get_key", lambda ref: KEYS.get(ref or "") or ("tiktok" if ref == "tt" else None))
    api = NativeApi(Host(col))
    device = SimpleNamespace(key="k1", name="Galaxy")
    api.caller = SimpleNamespace(pairing=SimpleNamespace(devices=[device]), key="k1", name="Companion")
    yield api
    NativeApi._key_asks.clear()


def test_keys_go_only_after_send(api, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="sprigcast.control.native")
    assert api.run("phone.streamKeys", {}) == {"waiting": True}
    assert api.run("phone.streamKeys", {}) == {"waiting": True}  # asked once, not twice
    assert len(api.host.asked) == 1 and api.host.asked[0][0] == "Galaxy"
    api.host.asked[0][1](True)
    places = api.run("phone.streamKeys", {})["places"]
    assert [(p["service"], p["key"]) for p in places] == [
        ("twitch", "live_123_secret"), ("youtube", "abcd-efgh"), ("kick", "sk_kick"), ("tiktok", "tiktok")]
    # TikTok goes with its own server URL (it has no fixed one); one without a URL and sign-in-only places stay
    assert places[3]["server"] == "rtmp://push.tiktok.example/live/" and places[3]["place"] == "tt"
    assert "phone keys: 1 TikTok place handed over, 1 left out (no server URL saved)" in caplog.text
    assert "tiktok.example" not in caplog.text and "sk_kick" not in caplog.text
    assert places[0]["server"] == "rtmp://live.twitch.tv/app" and places[2]["server"] == "rtmps://kick.example/app/"
    assert places[2]["shape"] == "vertical" and places[0]["place"] == "tw" and places[0]["name"]
    assert api.run("phone.streamKeys", {}) == {"waiting": True}  # handed over once: a new call asks again
    assert len(api.host.asked) == 2


def test_dont_send_or_no_answer_is_declined(api, monkeypatch):
    api.run("phone.streamKeys", {})
    api.host.asked[0][1](False)
    with pytest.raises(ApiError) as caught:
        api.run("phone.streamKeys", {})
    assert caught.value.code == "declined"
    api.run("phone.streamKeys", {})
    later = native._monotonic() + 61
    monkeypatch.setattr(native, "_monotonic", lambda: later)
    with pytest.raises(ApiError) as caught:
        api.run("phone.streamKeys", {})
    assert caught.value.code == "declined"
    api.host.asked[1][1](True)  # Send pressed too late: nothing waits for it
    assert not NativeApi._key_asks


def test_only_a_paired_device_may_ask(api, caplog):
    api.caller = SimpleNamespace(pairing=SimpleNamespace(devices=[]), key="", name="Streamer.bot")
    with pytest.raises(ApiError) as caught:
        api.run("phone.streamKeys", {})
    assert caught.value.code == "not_allowed" and caught.value.extra["reason"] == "not_paired"
    api.caller = None  # a web link
    with pytest.raises(ApiError):
        api.run("phone.streamKeys", {})
    assert not api.host.asked


def test_keys_never_reach_the_log(api, caplog):
    caplog.set_level("DEBUG")
    api.run("phone.streamKeys", {})
    api.host.asked[0][1](True)
    api.run("phone.streamKeys", {})
    assert not any(k in caplog.text for k in KEYS.values())


def test_the_pc_card_sends_only_on_send(monkeypatch):
    from PySide6.QtWidgets import QWidget

    from sprigcast.app import theme
    from sprigcast.app.control_server import WindowHost

    app = _qt()
    theme.apply_theme(app)
    window = QWidget()
    host = WindowHost(window)
    said = []
    card = host.ask_send_keys("Galaxy", said.append)
    assert card.isVisible() and "Galaxy" in card.label.text()
    no, yes = card._buttons
    assert no.isDefault() and not yes.isDefault()  # Enter never sends them
    card._shown_at = 0  # past the half second a fresh card ignores presses
    yes.click()
    app.processEvents()
    assert said == [True]
    card = host.ask_send_keys("Galaxy", said.append)
    card.reject()  # Esc or closing it
    app.processEvents()
    assert said == [True, False]
    window.close()


def test_in_the_spec():
    assert "phone.streamKeys" in FEATURES and "phone.streamKeys" in spec.ANSWERS
    assert "declined" in spec.ERROR_CODES and "not_paired" in spec.ERROR_REASONS
