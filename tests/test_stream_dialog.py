import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication  # noqa: E402

from sprigcast.core.scene import Canvas, Output, SceneCollection  # noqa: E402
from sprigcast.output.stream import SERVICES  # noqa: E402


@pytest.fixture
def fake_keyring(monkeypatch):
    import keyring

    store = {}
    monkeypatch.setattr(keyring, "get_password", lambda svc, ref: store.get((svc, ref)))
    monkeypatch.setattr(keyring, "set_password", lambda svc, ref, key: store.__setitem__((svc, ref), key))
    monkeypatch.setattr(keyring, "delete_password", lambda svc, ref: store.pop((svc, ref), None))
    return store


def test_dialog_saves_outputs_and_keys_only_to_keyring(fake_keyring):
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        outputs=[Output(id="out-twitch", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/twitch")],
    )
    d = StreamPage(col)
    d.key.setText("live_abc")
    d.key.textEdited.emit("live_abc")
    d._add()
    d.service.setCurrentIndex(d.service.findData("tiktok"))  # switches canvas to vertical
    d.server.setText("rtmp://push.tiktok.example/live")
    d.server.textEdited.emit("")
    d.key.setText("tt_key")
    d.key.textEdited.emit("")
    assert d.apply_to(col)
    assert [(o.service, o.canvas) for o in col.outputs] == [("twitch", "horizontal"), ("tiktok", "vertical")]
    assert col.outputs[1].server == "rtmp://push.tiktok.example/live"
    assert fake_keyring[("SprigCast", "sprigcast/twitch")] == "live_abc"
    assert fake_keyring[("SprigCast", col.outputs[1].key_ref)] == "tt_key"
    assert "live_abc" not in col.model_dump_json() and "tt_key" not in col.model_dump_json()


def test_picking_tiktok_applies_its_preset(fake_keyring):
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
    )
    d = StreamPage(col)
    d._add()
    d.service.setCurrentIndex(d.service.findData("tiktok"))
    out = d.outputs[0]
    assert (out.canvas, out.size, out.fps, out.bitrate_kbps) == ("vertical", (720, 1280), 30, 4000)
    assert not d.bandwidth_test.isVisibleTo(d)
    d.service.setCurrentIndex(d.service.findData("twitch"))
    assert (out.canvas, out.size, out.fps, out.bitrate_kbps) == ("horizontal", None, None, 6000)
    assert d.bandwidth_test.isVisibleTo(d)
    d.bandwidth_test.setChecked(True)
    assert out.bandwidth_test


def test_twitch_account_row(fake_keyring, monkeypatch):
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import twitch_auth

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        outputs=[Output(id="out-twitch", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/twitch")],
    )
    d = StreamPage(col)
    assert d.twitch_row.isVisibleTo(d) and d.twitch_button.text() == "Sign In"
    assert not d.use_account.isVisibleTo(d)
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "surakage")
    d._show_service(d.outputs[0])
    assert d.twitch_label.toolTip() == "Connected as surakage" and "surakage" in d.twitch_label.text() and d.use_account.isVisibleTo(d)
    # (Dew, build 18) Twitch turned down renewing the sign-in: no green tick, it says so and Reconnect shows
    monkeypatch.setattr(twitch_auth, "_turned_down", "old-refresh")
    d._show_service(d.outputs[0])
    assert "Sign-in expired" in d.twitch_label.text() and "✓" not in d.twitch_label.text()
    assert d.twitch_reconnect.isVisibleTo(d)
    monkeypatch.setattr(twitch_auth, "_turned_down", "")
    d._show_service(d.outputs[0])
    d.use_account.setChecked(True)
    assert d.outputs[0].twitch_account
    assert not d.key_row.isVisibleTo(d)  # the key comes from the account, nothing to paste
    d.service.setCurrentIndex(d.service.findData("tiktok"))
    assert not d.twitch_row.isVisibleTo(d) and not d.outputs[0].twitch_account


def test_multitrack_and_advanced_options(fake_keyring, monkeypatch):
    monkeypatch.delenv("SPRIGCAST_TWITCH_VERTICAL", raising=False)  # the vertical row shows
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        outputs=[Output(id="out-twitch", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/twitch")],
    )
    d = StreamPage(col)
    assert not d.extra_canvas.isEnabled()  # Enhanced off
    d.enhanced.setChecked(True)
    assert d.enhanced_kbps_auto.isChecked() and not d.enhanced_kbps.isEnabled()
    d.enhanced_kbps_auto.setChecked(False)
    assert d.outputs[0].enhanced_max_kbps == 8000  # a sensible start, not 0
    d.enhanced_tracks_auto.setChecked(False)
    d.enhanced_tracks.setValue(2)
    d.extra_canvas.setCurrentIndex(d.extra_canvas.findData("vertical"))
    out = d.outputs[0]
    assert out.enhanced and out.enhanced_vertical and out.enhanced_max_tracks == 2
    d.enhanced_tracks_auto.setChecked(True)
    assert d.outputs[0].enhanced_max_tracks == 0
    assert d.limits.isVisibleTo(d) and "6000 kbps" in d.limits.text()
    d.ignore_recommendations.setChecked(True)
    assert d.outputs[0].ignore_recommendations and not d.limits.isVisibleTo(d)
    d2 = StreamPage(SceneCollection(canvases=col.canvases, outputs=[d.outputs[0]]))
    assert d2.extra_canvas.currentData() == "vertical" and not d2.enhanced_kbps_auto.isChecked()


def test_add_starts_a_blank_place_until_a_service_is_picked(fake_keyring):
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import NEW_PLACE, PICK_SERVICE, StreamPage

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        outputs=[Output(id="out-twitch", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/twitch")],
    )
    d = StreamPage(col)
    d._add()
    new = d.outputs[-1]
    assert new.service is None and not new.enabled
    assert d.service.currentText() == PICK_SERVICE and d.hero.text() == NEW_PLACE
    assert d.list.item(1).text() == f"{NEW_PLACE}\n{PICK_SERVICE}"
    assert not d._picture_section.isVisibleTo(d) and not d.key_row.isVisibleTo(d) and not d.enabled.isVisibleTo(d)
    assert d.apply_to(col) and [o.id for o in col.outputs] == ["out-twitch"]  # left blank: not kept
    d.list.setCurrentRow(0)
    d.list.setCurrentRow(1)
    assert d.service.currentText() == PICK_SERVICE  # still blank when you come back to it
    d.service.setCurrentIndex(d.service.findData("youtube"))
    assert new.service == "youtube" and new.enabled and d._picture_section.isVisibleTo(d)
    assert d.list.item(1).text().startswith("YouTube")
    assert d.apply_to(col) and [o.service for o in col.outputs] == ["twitch", "youtube"]
    d.list.setCurrentRow(0)
    assert d.service.currentData() == "twitch" and d._picture_section.isVisibleTo(d)


def test_switching_service_clears_the_old_server(fake_keyring):
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id="yt", type="stream", service="youtube", canvas="horizontal", key_ref="sprigcast/yt")],
    )
    d = StreamPage(col)
    assert "youtube.com" in d.server.text()
    kick = SERVICES["kick"].default_server  # the same for every streamer: filled in, still changeable
    d.service.setCurrentIndex(d.service.findData("kick"))
    assert d.server.text() == kick and d.outputs[0].server == kick
    d.service.setCurrentIndex(d.service.findData("custom"))
    assert d.server.text() == ""
    d.server.setText("rtmp://mine.example/live")
    d.server.textEdited.emit("")
    assert d.outputs[0].server == "rtmp://mine.example/live"
    d.service.setCurrentIndex(d.service.findData("kick"))
    assert d.outputs[0].server == kick  # the old custom server never carries over


def test_a_place_signs_in_once_then_gets_its_key_from_the_account(fake_keyring, monkeypatch):
    app = QApplication.instance() or QApplication([])
    import time

    from sprigcast.app import signin_dialog
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import service_signin, stream_details

    monkeypatch.setattr(service_signin, "available", lambda s: s in ("youtube", "kick"))
    outcome = {"fetched": service_signin.Fetched(account="Sloth Bloom", key="yt-key"), "error": None}
    signed_in = {"youtube": ""}
    monkeypatch.setattr(stream_details, "account", lambda s: signed_in.get(s, ""))

    class FakeDialog:
        def __init__(self, service, parent, **kw):
            self.fetched, self.error = outcome["fetched"], outcome["error"]
            if self.fetched is not None:
                signed_in[service] = self.fetched.account  # the one sign-in signs the platform in everywhere

        def exec(self):
            return self.fetched is not None

        def deleteLater(self):
            pass

    monkeypatch.setattr(signin_dialog, "SignInDialog", FakeDialog)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id="yt", type="stream", service="youtube", canvas="horizontal", key_ref="sprigcast/yt")],
    )
    d = StreamPage(col)
    assert d.signin_state.text() == "" and d.sign_in_button.text() == "Sign In"
    d._sign_in_clicked()
    assert d.signin_state.toolTip() == "Signed in as Sloth Bloom" and d.sign_in_button.text() == "Get Key"
    assert d.sign_out_button.isVisibleTo(d)  # signing out lives on the place now (no Accounts tab)
    assert d.key.text() == "yt-key" and d.apply_to(col) and col.outputs[0].account == "Sloth Bloom"
    d.key.setText("")
    monkeypatch.setattr(service_signin, "key_from_account",
                        lambda s, vertical=False: service_signin.Fetched(account="Sloth Bloom", key="yt-key-2"))
    d._sign_in_clicked()  # Get key: straight from the account, on a worker
    deadline = time.time() + 3
    while d.key.text() != "yt-key-2" and time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert d.key.text() == "yt-key-2"
    signed_in["youtube"] = ""
    outcome.update(fetched=None, error="YouTube said 403: Live streaming isn't on for this YouTube channel yet.")
    d._sign_in_clicked()
    assert d.signin_error.isVisibleTo(d) and "isn't on" in d.signin_error.text()
    d.service.setCurrentIndex(d.service.findData("kick"))  # the error and the account belong to the old service
    assert not d.signin_error.isVisibleTo(d) and d.outputs[0].account == ""


def test_keys_are_read_only_when_a_place_is_shown(fake_keyring, monkeypatch):
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app import stream_dialog

    reads = []
    real = stream_dialog.get_key
    monkeypatch.setattr(stream_dialog, "get_key", lambda ref: reads.append(ref) or real(ref))
    fake_keyring[("SprigCast", "k/b")] = "bee"
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id=i, type="stream", service="custom", canvas="horizontal", key_ref=f"k/{i}") for i in "abc"],
    )
    d = stream_dialog.StreamPage(col)
    assert reads == ["k/a"]
    d.list.setCurrentRow(1)
    assert reads == ["k/a", "k/b"] and d.key.text() == "bee"
    d.list.setCurrentRow(2)
    d._remove()  # never shown before removing? still deleted from the store
    fake_keyring[("SprigCast", "k/c")] = "sea"
    d2 = stream_dialog.StreamPage(col)
    d2.list.setCurrentRow(2)
    d2.list.setCurrentRow(0)
    d2.outputs.pop(2)
    d2._saved_keys.setdefault("k/c", None)
    d2.keys["k/c"] = ""
    assert d2.apply_to(col) and fake_keyring.get(("SprigCast", "k/c"), "") == ""


def test_sign_out_on_a_place_signs_the_platform_out(fake_keyring, monkeypatch):
    QApplication.instance() or QApplication([])
    from sprigcast.app import accounts_page
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import service_signin, stream_details

    monkeypatch.setattr(service_signin, "available", lambda s: s in ("youtube", "kick"))
    signed_in = {"kick": "slothbloom"}
    monkeypatch.setattr(stream_details, "account", lambda s: signed_in.get(s, ""))
    gone = []

    def sign_out(service):
        gone.append(service)
        signed_in[service] = ""
        return ""

    monkeypatch.setattr(accounts_page, "sign_out", sign_out)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id="k", type="stream", service="kick", canvas="horizontal", key_ref="sprigcast/k")],
    )
    d = StreamPage(col)
    assert d.signin_state.toolTip() == "Signed in as slothbloom" and d.sign_out_button.isVisibleTo(d)
    d.sign_out_button.click()
    assert gone == ["kick"] and d.signin_state.text() == ""
    assert not d.sign_out_button.isVisibleTo(d) and d.sign_in_button.text() == "Sign In"


def test_signing_out_of_tiktok_forgets_the_name_on_the_place(fake_keyring, monkeypatch):
    """TikTok's sign-in only names the account, so a name kept on the place after Sign out would be wrong."""
    QApplication.instance() or QApplication([])
    from sprigcast.app import accounts_page
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import service_signin, stream_details

    monkeypatch.setattr(service_signin, "available", lambda s: s == "tiktok")
    signed_in = {"tiktok": "Sloth (@sloth)"}
    monkeypatch.setattr(stream_details, "account", lambda s: signed_in.get(s, ""))
    monkeypatch.setattr(accounts_page, "sign_out", lambda s: signed_in.update({s: ""}) or "")
    col = SceneCollection(
        canvases=[Canvas(id="vertical", width=1080, height=1920)],
        outputs=[Output(id="t", type="stream", service="tiktok", canvas="vertical", key_ref="sprigcast/t",
                        account="Sloth (@sloth)")],
    )
    d = StreamPage(col)
    assert d.signin_state.toolTip() == "Signed in as Sloth (@sloth)" and not d.sign_in_button.isVisibleTo(d)
    d.sign_out_button.click()
    assert d.signin_state.text() == "" and d.sign_in_button.text() == "Sign In"
    assert d.sign_in_button.isVisibleTo(d) and not d.sign_out_button.isVisibleTo(d)


def test_twitch_place_shows_sign_out_once_connected(fake_keyring, monkeypatch):
    QApplication.instance() or QApplication([])
    from sprigcast.app import accounts_page
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import twitch_auth

    login = {"name": "sloth"}
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: login["name"])
    monkeypatch.setattr(twitch_auth, "connected_account", lambda: login["name"] or None)
    monkeypatch.setattr(accounts_page, "sign_out", lambda s: login.update(name="") or "")
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id="t", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/t")],
    )
    d = StreamPage(col)
    assert d.twitch_sign_out.isVisibleTo(d) and not d.twitch_button.isVisibleTo(d)
    d.twitch_sign_out.click()
    assert not d.twitch_sign_out.isVisibleTo(d) and d.twitch_button.isVisibleTo(d)


def test_a_login_never_recorded_is_looked_up_off_the_window_thread_and_filled_in(fake_keyring, monkeypatch):
    """Opening the password store while the Stream page was being made held it 16.6 s on a cold build machine."""
    import threading
    import time

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import twitch_auth

    asked_on, recorded, gate = [], [], threading.Event()

    def slow_store():
        asked_on.append(threading.current_thread() is threading.main_thread())
        gate.wait(5)
        return "surakage"

    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: recorded[-1] if recorded else None)
    monkeypatch.setattr(twitch_auth, "connected_account", slow_store)
    monkeypatch.setattr(twitch_auth, "_announce", recorded.append)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id="out-twitch", type="stream", service="twitch", canvas="horizontal")],
    )
    began = time.monotonic()
    d = StreamPage(col)  # made while the store is still busy
    d._show_service(d.outputs[0])  # shown again meanwhile: one lookup, not two
    assert time.monotonic() - began < 2 and not d.use_account.isVisibleTo(d)
    gate.set()
    end = time.monotonic() + 5
    # (Its own answer is waited for: a Stream page left over from an earlier test, its lookup done meanwhile, records
    # "" through the same call, and the wait ended on that one. CI, 2026-11-28.)
    while "surakage" not in recorded and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert asked_on == [False] and "surakage" in recorded
    assert d.twitch_label.toolTip() == "Connected as surakage" and "surakage" in d.twitch_label.text() and d.use_account.isVisibleTo(d)
    assert not d._twitch_poll.isActive()


def test_expert_settings_never_bring_back_another_services_account_row(fake_keyring, monkeypatch):
    """User 2026-11-19: on a Twitch place the Account card showed "Connected as … Sign out" and, under it, a
    second "Account: Sign in, Sign out" row (YouTube and Kick's), with Expert settings on."""
    QApplication.instance() or QApplication([])
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "sloth")
    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "sloth")
    d = StreamPage(SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/t")]))
    d.show()
    for on in (True, False, True):
        d.set_expert(on)
        assert d.twitch_row.isVisibleTo(d) and d.twitch_sign_out.isVisibleTo(d)
        assert not d.signin_row.isVisibleTo(d) and not d.signin_label.isVisibleTo(d)
        assert not d.twitch_button.isVisibleTo(d)  # connected: no "Connect Account" beside "Connected as"
    d.close()


def test_enhanced_off_and_on_again_keeps_the_extra_canvas(fake_keyring, monkeypatch):
    """Dew, build 18: Enhanced off, Save, on again: Extra Canvas went from Vertical to None."""
    monkeypatch.delenv("SPRIGCAST_TWITCH_VERTICAL", raising=False)
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import enhanced

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        outputs=[Output(id="out-twitch", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/t",
                        enhanced=True, enhanced_vertical=True)],
    )
    d = StreamPage(col)
    d.enhanced.setChecked(False)
    out = d.outputs[0]
    assert not out.enhanced and not enhanced.sends_vertical(out)  # nothing extra goes out while it's off
    d = StreamPage(SceneCollection(canvases=col.canvases, outputs=[out]))
    d.enhanced.setChecked(True)
    assert d.extra_canvas.currentData() == "vertical" and enhanced.sends_vertical(d.outputs[0])


def test_the_additional_canvas_says_the_size_the_place_sends_it_at(fake_keyring, monkeypatch):
    """A 720p Twitch place sends the vertical at 720x1280 (live 2026-11-23: Twitch offered only 1080p for it)."""
    monkeypatch.delenv("SPRIGCAST_TWITCH_VERTICAL", raising=False)
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
        outputs=[Output(id="out-twitch", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/t",
                        size=(1280, 720), enhanced=True, enhanced_vertical=True)],
    )
    d = StreamPage(col)
    row = d.extra_canvas.findData("vertical")
    assert d.extra_canvas.itemText(row) == "Vertical (720×1280)"
    d.size_box.setCurrentIndex(d.size_box.findData(""))  # the canvas's own size
    assert d.extra_canvas.itemText(row) == "Vertical (1080×1920)"


def test_a_place_picks_everything_or_vod_safe_sound(fake_keyring):
    """(Root PR 1372, Game Awards co-stream) Sound: Everything or VOD-safe per place; hidden with Twitch Enhanced."""
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id="yt", type="stream", service="youtube", canvas="horizontal", key_ref="sprigcast/yt"),
                 Output(id="tw", type="stream", service="twitch", canvas="horizontal", key_ref="sprigcast/tw",
                        enhanced=True)],
    )
    d = StreamPage(col)
    assert d.audio.currentData() == "stream" and d.audio.currentText() == "Everything"
    assert d._picture_form.isRowVisible(d._audio_row)
    d.audio.setCurrentIndex(d.audio.findData("vod"))
    assert d.apply_to(col) and col.outputs[0].audio == "vod"
    d.list.setCurrentRow(1)
    assert not d._picture_form.isRowVisible(d._audio_row)  # Enhanced always sends everything
    assert col.outputs[1].audio == "stream"


def test_split_paste_knows_a_server_from_a_key():
    from sprigcast.app.stream_dialog import split_paste

    server = "rtmp://push-rtmp-l11-va01.tiktokcdn.com/game/"
    assert split_paste(server) == (server, "")
    assert split_paste("  stream-123?expire=1&sign=ab  \n") == ("", "stream-123?expire=1&sign=ab")
    assert split_paste(f"{server}\nstream-123") == (server, "stream-123")
    assert split_paste(f"Stream Key: stream-123\nServer URL: {server}") == (server, "stream-123")
    for nothing in ("", "   ", "https://www.tiktok.com/live", "copy this then that and the other thing now",
                    f"{server} {server}", "one two"):
        assert split_paste(nothing) == ("", ""), nothing


def test_tiktok_paste_fills_each_box_from_what_was_copied_and_never_logs_it(fake_keyring, caplog):
    import logging

    app = QApplication.instance() or QApplication([])
    from sprigcast.app.stream_dialog import StreamPage

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
    )
    d = StreamPage(col)
    d._add()
    d.service.setCurrentIndex(d.service.findData("tiktok"))
    assert d.paste_button.isVisibleTo(d)
    clip = app.clipboard()
    with caplog.at_level(logging.INFO):
        clip.setText("rtmp://push.tiktok.example/game/")
        d.paste_button.click()
        assert d.server.text() == "rtmp://push.tiktok.example/game/" and d.key.text() == ""
        clip.setText("stream-secret-123")
        d.paste_button.click()  # the key copied next: the server stays
        assert d.server.text() == "rtmp://push.tiktok.example/game/" and d.key.text() == "stream-secret-123"
        tip = d.help.text()
        clip.setText("hello there friend")
        d.paste_button.click()
        assert d.key.text() == "stream-secret-123" and d.help.text() != tip  # nothing changed; says to copy first
        clip.setText("stream-secret-456")
        d.paste_button.click()
        assert d.help.text() == tip
    assert d.apply_to(col)
    assert col.outputs[0].server == "rtmp://push.tiktok.example/game/"
    assert fake_keyring[("SprigCast", col.outputs[0].key_ref)] == "stream-secret-456"
    assert "secret" not in caplog.text and "Paste put in the key" in caplog.text
    d.service.setCurrentIndex(d.service.findData("twitch"))
    assert not d.paste_button.isVisibleTo(d)  # TikTok's alone
    clip.clear()


def test_tiktok_get_key_opens_its_page_and_copies_fill_both_boxes(fake_keyring, caplog, monkeypatch):
    import logging

    from PySide6.QtGui import QDesktopServices

    app = QApplication.instance() or QApplication([])
    from sprigcast.app import stream_dialog
    from sprigcast.app.stream_dialog import StreamPage

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080), Canvas(id="vertical", width=1080, height=1920)],
    )
    d = StreamPage(col)
    d.show()
    d._add()
    d.service.setCurrentIndex(d.service.findData("tiktok"))
    assert d.get_key_button.isVisibleTo(d)
    clip = app.clipboard()
    tip = d.help.text()
    with caplog.at_level(logging.INFO):
        clip.setText("before Get Key")  # nothing is read before the press
        d.get_key_button.click()
        assert opened == [stream_dialog.GET_KEY_URLS["tiktok"]] and d.help.text() != tip
        clip.setText("a note about something else")
        app.processEvents()
        clip.setText("Hunter2-password!")  # (Petal) a password copied to sign in to TikTok: one word, not a key
        app.processEvents()
        assert d.server.text() == "" and d.key.text() == ""
        assert d.help.text() == stream_dialog.tr("Press Paste to use what you copied.")  # in case it's the key
        clip.setText("rtmp://push.tiktok.example/game/")
        app.processEvents()
        assert d.server.text() == "rtmp://push.tiktok.example/game/" and d._watch is not None
        clip.setText("stream-secret-789?expire=1&sign=ab")
        app.processEvents()
        assert d.key.text() == "stream-secret-789?expire=1&sign=ab"
        assert d._watch is None and d.help.text() == tip  # both in: it stops by itself
        clip.setText("stream-other-000")
        app.processEvents()
        assert d.key.text() == "stream-secret-789?expire=1&sign=ab"  # not watching any more
    assert "secret" not in caplog.text and "copies stopped filling the boxes (both are in)" in caplog.text
    d.get_key_button.click()
    d.hide()
    assert d._watch is None  # closing stops it
    d.service.setCurrentIndex(d.service.findData("twitch"))
    assert not d.get_key_button.isVisibleTo(d)
    clip.clear()


def test_a_used_tiktok_key_says_to_get_a_fresh_one(fake_keyring):
    from sprigcast.core.scene import Output
    from sprigcast.output.stream import used_key_warnings

    fresh = Output(id="t1", type="stream", service="tiktok", canvas="vertical", key_ref="sprigcast/t1")
    used = fresh.model_copy(update={"key_used_at": 1.0})
    twitch = Output(id="w1", type="stream", service="twitch", canvas="horizontal", key_used_at=1.0)
    assert used_key_warnings([fresh, twitch]) == []
    assert used_key_warnings([used], now=1.0 + 10 * 60) == []  # the same live going on: a move back, a restart
    (line,) = used_key_warnings([used])
    assert line.startswith("This TikTok Stream Key was already used for a live") and "Get Key" in line
    from sprigcast.app.stream_dialog import StreamPage

    QApplication.instance() or QApplication([])
    col = SceneCollection(canvases=[Canvas(id="vertical", width=1080, height=1920)], outputs=[used])
    d = StreamPage(col)
    d.list.setCurrentRow(0)
    d.key.setText("stream-new-key")
    d._edited()
    assert d.apply_to(col) and col.outputs[0].key_used_at == 0.0  # a new key: not used yet


@pytest.mark.parametrize("service", ["youtube", "kick", "tiktok"])
def test_every_sign_in_is_green(fake_keyring, monkeypatch, service):
    """(user 01-02 "Yes to all", Petal pick 2) YouTube, Kick and TikTok's Sign In was red (12-02); now it's Twitch's
    green. Red stays for Sign Out."""
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app import theme
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import service_signin, stream_details

    monkeypatch.setattr(service_signin, "available", lambda s: s == service)
    monkeypatch.setattr(stream_details, "account", lambda s: "")
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id="p", type="stream", service=service, canvas="horizontal", key_ref="sprigcast/p")],
    )
    d = StreamPage(col)
    assert d.sign_in_button.text() == "Sign In"
    assert d.sign_in_button.styleSheet() == theme.SMALL_PILL_STYLE + theme.SAVE_COLORS  # Twitch's own pill
    assert d.sign_out_button.styleSheet() == theme.REMOVE_PILL


def test_server_and_key_fold_under_use_a_stream_key_instead(fake_keyring, monkeypatch):
    """(user 01-02 "Yes to all", Petal pick 1) a place you sign in to folds its Server and Stream Key; they open by
    themselves for a typed key, a place with no sign-in, or Fix; folding never clears a key."""
    app = QApplication.instance() or QApplication([])  # noqa: F841
    from sprigcast.app.stream_dialog import StreamPage
    from sprigcast.output import service_signin, stream_details

    monkeypatch.setattr(service_signin, "available", lambda s: s in ("youtube", "kick", "tiktok"))
    monkeypatch.setattr(stream_details, "account", lambda s: "")
    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        outputs=[Output(id=s, type="stream", service=s, canvas="horizontal", key_ref=f"sprigcast/{s}")
                 for s in ("youtube", "kick", "facebook", "tiktok")],
    )
    fake_keyring[("SprigCast", "sprigcast/kick")] = "sk_typed"
    d = StreamPage(col)

    def show(oid):
        d.list.setCurrentRow(next(i for i, o in enumerate(d.outputs) if o.id == oid))
        return not d.key_fold.isHidden(), not d._key_section.isHidden()

    assert show("youtube") == (True, False)  # folded: Sign In fills them
    assert show("kick") == (True, True)  # a typed key: open
    assert show("facebook") == (False, True)  # no sign-in: no fold, open
    assert show("tiktok") == (False, True)  # TikTok's sign-in never gives a key
    show("youtube")
    d.open_key("youtube", "Fix")
    assert not d._key_section.isHidden() and d.key_fold.isChecked()
    d.key.setText("typed-now")
    d.key_fold.setChecked(False)
    assert d._key_section.isHidden() and d.key.text() == "typed-now"  # folding only hides
