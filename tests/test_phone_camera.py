"""The Phone Camera: a phone on the same Wi-Fi sends its camera to SprigCast through a page SprigCast serves
itself (app/phone_server.py), found by a QR code SprigCast draws itself (core/qr.py), over HTTPS with a
certificate SprigCast makes itself (core/selfsigned.py)."""

import json
import logging
import re
import socket
import ssl
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from sprigcast.app import phone_server
from sprigcast.core import qr, selfsigned


def _read_qr(modules):
    cv2 = pytest.importorskip("cv2")
    img = np.pad(np.where(np.array(modules, dtype=bool), 0, 255).astype(np.uint8), 4, constant_values=255)
    img = cv2.resize(img, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
    return cv2.QRCodeDetector().detectAndDecode(img)[0]


@pytest.mark.parametrize("text", ["https://192.168.1.23:4466/phone/AbCdEf123456_-xy", "a", "x" * 60, "y" * 150])
def test_the_qr_code_reads_back(text):
    assert _read_qr(qr.encode(text)) == text


def test_the_certificate_serves_https(tmp_path):
    cert, key = selfsigned.make(["192.168.1.23"])
    (tmp_path / "c.pem").write_text(cert)
    (tmp_path / "k.pem").write_text(key)
    server_side = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_side.load_cert_chain(tmp_path / "c.pem", tmp_path / "k.pem")
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]

    def serve():
        conn, _ = listener.accept()
        with server_side.wrap_socket(conn, server_side=True) as s:
            s.sendall(b"ok")

    threading.Thread(target=serve, daemon=True).start()
    client = ssl.create_default_context()
    client.load_verify_locations(tmp_path / "c.pem")  # its own signature checks out
    client.check_hostname = False
    with client.wrap_socket(socket.create_connection(("127.0.0.1", port), timeout=5)) as s:
        assert s.recv(2) == b"ok"
    listener.close()


def test_only_home_addresses_are_served():
    assert phone_server.is_home("192.168.1.40") and phone_server.is_home("10.0.0.2") and phone_server.is_home("::1")
    assert not phone_server.is_home("8.8.8.8") and not phone_server.is_home("2001:4860::1")


@pytest.fixture
def server(tmp_path):
    srv = phone_server.PhoneServer(tmp_path)
    srv.use(["code1"])
    yield srv
    srv.use([])
    srv.stop()


def _get(url, data=None, key=None):
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    request = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                     headers={"X-Key": key} if key else {})
    with urllib.request.urlopen(request, context=context if url.startswith("https") else None, timeout=5) as r:
        return r.status, r.read()


def test_the_phone_and_the_leaf_meet_through_the_server(server):
    phone = f"https://127.0.0.1:{server.phone_port}/phone/code1"
    view = server.view_url("code1")
    assert _get(phone)[0] == 200 and b"getUserMedia" in _get(phone)[1]
    assert _get(view)[0] == 200 and b"RTCPeerConnection" in _get(view)[1]
    assert _get(view + "/offer?after=0")[0] == 204
    key = _pair(server)
    assert json.loads(_get(phone + "/offer", b"offer sdp", key)[1]) == {"id": 1}
    assert json.loads(_get(view + "/offer?after=0")[1]) == {"id": 1, "sdp": "offer sdp"}
    assert _get(view + "/offer?after=1")[0] == 204  # nothing newer
    assert _get(phone + "/answer?id=1", key=key)[0] == 204
    _get(view + "/answer?id=1", b"answer sdp")
    assert json.loads(_get(phone + "/answer?id=1", key=key)[1]) == {"sdp": "answer sdp"}
    assert not server.connected("code1")
    _get(phone + "/state", b"live", key)
    assert server.connected("code1")


def _pair(server, code="code1"):
    url = f"https://127.0.0.1:{server.phone_port}/phone/{code}/pair"
    return json.loads(_get(url, server.pin(code).encode())[1])["key"]


def _status(url, data=None, key=None):
    try:
        return _get(url, data, key)[0]
    except urllib.error.HTTPError as err:
        return err.code


def test_a_phone_needs_the_6_digit_code_before_it_sends(server, monkeypatch):
    """User 2026-11-26: after the QR code, the phone enters the code SprigCast shows. Without it the page loads but
    nothing else answers, and a wrong code is turned down."""
    monkeypatch.setattr(phone_server, "WRONG_S", 0.0)
    phone = f"https://127.0.0.1:{server.phone_port}/phone/code1"
    pin = server.pin("code1")
    assert len(pin) == 6 and pin.isdigit() and server.pin("code1") == pin
    assert _status(phone) == 200
    assert _status(phone + "/offer", b"sdp") == 401 and _status(phone + "/answer?id=1") == 401
    assert _status(phone + "/state", b"live") == 401 and not server.connected("code1")
    assert _status(phone + "/offer", b"sdp", "made-up") == 401
    wrong = f"{(int(pin) + 1) % 1_000_000:06d}"
    assert _status(phone + "/pair", wrong.encode()) == 403 and not server.paired("code1")
    key = _pair(server)
    assert server.paired("code1") and _status(phone + "/offer", b"sdp", key) == 200
    assert key not in (server.folder / "paired.json").read_text()  # only its hash is kept
    again = phone_server.PhoneServer(server.folder)  # the next start: the phone stays paired
    with again.lock:
        assert again.knows("code1", key) and not again.knows("code1", "other")
    server.forget("code1")
    assert _status(phone + "/offer", b"sdp", key) == 401


def test_too_many_wrong_codes_make_a_new_one(server, monkeypatch, caplog):
    monkeypatch.setattr(phone_server, "WRONG_S", 0.0)
    phone = f"https://127.0.0.1:{server.phone_port}/phone/code1/pair"
    pin = server.pin("code1")
    wrong = f"{(int(pin) + 1) % 1_000_000:06d}".encode()
    with caplog.at_level(logging.INFO, logger="sprigcast.app.phone_server"):
        for _ in range(phone_server.TRIES):
            assert _status(phone, wrong) == 403
    assert server.pin("code1") != pin
    assert _status(phone, server.pin("code1").encode()) == 429  # paused for a while, even with the new one
    assert "wrong pairing codes" in caplog.text and pin not in caplog.text
    server._paused.clear()
    assert _status(phone, server.pin("code1").encode()) == 200
    assert _status(phone, "١٢٣٤٥٦".encode()) == 403  # digits from other scripts are no code


def test_a_wrong_code_finds_nothing(server):
    with pytest.raises(urllib.error.HTTPError) as err:
        _get(f"https://127.0.0.1:{server.phone_port}/phone/guess")
    assert err.value.code == 404
    with pytest.raises(urllib.error.HTTPError):
        _get(f"http://127.0.0.1:{server.view_port}/phone/code1")  # the view port serves only the view
    # The page helper asks for an icon at each start: no 404 in chromium.log for it (Dew, 0.7 build 4)
    assert _get(f"http://127.0.0.1:{server.view_port}/favicon.ico") == (204, b"")


def test_the_server_runs_only_while_a_leaf_needs_it(tmp_path, monkeypatch):
    """26t (2026-11-26): it stopped two seconds after a bloom switch and started again when the bloom came back,
    cutting off the phone. A leaf gone for a moment keeps it (and its phone) running; gone for good, it stops."""
    import time

    monkeypatch.setattr(phone_server, "STOP_AFTER_S", 0.3)
    srv = phone_server.PhoneServer(tmp_path)
    srv.use([])
    assert not srv.running
    srv.use(["a"])
    assert srv.running and (tmp_path / "phone.crt").is_file()
    srv.sessions["a"] = phone_server.Session()
    port = srv.phone_port
    srv.use([])
    assert srv.running  # not at once
    srv.use(["a"])  # back within the moment
    time.sleep(0.5)
    assert srv.running and srv.phone_port == port and "a" in srv.sessions
    srv.use([])
    deadline = time.monotonic() + 3
    while srv.running and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not srv.running and not srv.sessions


def test_a_new_leaf_is_a_page_of_its_own(monkeypatch, tmp_path):
    from sprigcast.app import phone_camera
    from sprigcast.core.scene import SourceConfig

    a, b = phone_camera.new_settings(), phone_camera.new_settings(vertical=True)
    assert a["phone"] != b["phone"] and not a["keep_running"] and a["audio_to_mixer"]  # sleeps off screen
    assert (a["width"], a["height"]) == (1280, 720) and (b["width"], b["height"]) == (720, 1280)
    from sprigcast.audio.mixer import is_voice

    assert is_voice(SourceConfig(id="browser-1", kind="browser", name="Phone Camera", settings=a))  # Voice track
    monkeypatch.setattr(phone_camera, "_server", phone_server.PhoneServer(tmp_path))

    class Garden:
        sources = [SourceConfig(id="browser-1", kind="browser", name="Phone Camera",
                                settings={**a, "url": "http://127.0.0.1:1/view/" + a["phone"]})]

    try:
        assert phone_camera.sync(Garden) is True  # pointed at the port the view got
        assert Garden.sources[0].settings["url"] == phone_camera._server.view_url(a["phone"])
        assert phone_camera.sync(Garden) is False
    finally:
        Garden.sources = []
        phone_camera.sync(Garden)
    assert phone_camera._server._stop_later is not None  # stops a moment later
    phone_camera._server.stop()


def test_add_phone_camera_puts_in_a_phone_leaf_and_starts_its_page(tmp_path, monkeypatch):
    from sprigcast.app import phone_camera
    from test_add_menu import _window

    monkeypatch.setattr(phone_camera, "_server", phone_server.PhoneServer(tmp_path / "phone"))
    col, w = _window(tmp_path, monkeypatch)
    try:
        w.selected_scene_id = "a"
        w._add_blank("browser:phone", "Phone Camera")
        # (left column 12-27) a thing added to a bloom comes in its own sprig of the same name: the thing itself
        leaf = next(c for c in col.sources if c.name == "Phone Camera" and c.kind != "scene")
        assert leaf.kind == "browser" and leaf.settings["phone"] and w._look_kind(leaf) == "phone"
        assert phone_camera._server.running
        assert leaf.settings["url"] == phone_camera._server.view_url(leaf.settings["phone"])
        for scene in col.scenes:
            scene.items = [i for i in scene.items if i.source != leaf.id]
        col.sources.remove(leaf)
        w._changed()
        assert phone_camera._server._stop_later is not None  # stops a moment later
    finally:
        w.close()
        phone_camera._server.stop()


def test_a_browser_stalled_at_the_handshake_holds_up_no_one(server):
    """The secure handshake runs on each request's own thread: a connection that sends nothing (a browser at its
    warning page) didn't stop the next phone getting its page."""
    stalled = socket.create_connection(("127.0.0.1", server.phone_port), timeout=5)
    try:
        assert _get(f"https://127.0.0.1:{server.phone_port}/phone/code1")[0] == 200
    finally:
        stalled.close()


def test_a_failed_request_is_logged(server, monkeypatch, caplog):
    """The app has no console: a request that fails says so in the log instead of closing with nothing said."""
    import logging

    from sprigcast.app import phone_server

    monkeypatch.setattr(phone_server, "PHONE_PAGE", None)  # .encode() fails
    with caplog.at_level(logging.ERROR, logger="sprigcast.app.phone_server"):
        with pytest.raises(Exception):
            _get(f"https://127.0.0.1:{server.phone_port}/phone/code1")
        deadline = time.monotonic() + 3
        while "phone page failed" not in caplog.text and time.monotonic() < deadline:
            time.sleep(0.05)
    assert "a request to the phone page failed" in caplog.text
    assert "AttributeError" in caplog.text


def test_the_page_port_is_its_own(server):
    """While the phone page holds its port, nothing else can listen on it."""
    import sys

    other = socket.socket()
    try:
        if sys.platform != "win32":
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        with pytest.raises(OSError):
            other.bind(("0.0.0.0", server.phone_port))
            other.listen()
    finally:
        other.close()


def test_the_page_serves_with_truststore_standing_in(tmp_path, monkeypatch):
    """On Windows main.py lets truststore stand in for ssl.SSLContext; its contexts check the other side's
    certificate after the handshake and close the connection when there's none, as with every phone (PC
    2026-11-26: the page closed with nothing sent). The phone's page keeps Python's own."""
    original = ssl.SSLContext

    class Truststore(original):  # what truststore.inject_into_ssl() puts in its place
        def wrap_socket(self, sock, *args, **kwargs):
            s = super().wrap_socket(sock, *args, **kwargs)
            s.close()
            raise ssl.SSLCertVerificationError("no certificate from the other side")

    Truststore.__module__ = "truststore._api"

    # In place in the ssl module itself, as inject_into_ssl() does: ssl.py's own property setters then went round
    # and round through it (minimum_version: a stack overflow on every start, PC 2026-11-26).
    monkeypatch.setattr(ssl, "SSLContext", Truststore)
    srv = phone_server.PhoneServer(tmp_path)
    srv.use(["code1"])
    monkeypatch.setattr(ssl, "SSLContext", original)  # the test's own client
    try:
        assert _get(f"https://127.0.0.1:{srv.phone_port}/phone/code1")[0] == 200
    finally:
        srv.stop()


def test_the_leaf_page_says_what_it_receives(server, caplog):
    """On the PC the leaf stayed black with no word why (2026-11-26): its page now reports what arrives (once
    per change, nothing personal), and asks for VP8 first, decoded the same way in every page engine."""
    import logging

    view = server.view_url("code1")
    assert b"setCodecPreferences" in _get(view)[1]
    report = {"connection": "connected", "codec": "video/VP8", "frames": 12, "width": 1280, "height": 720,
              "audio": "arriving", "player": "playing-4", "ears": "running"}
    with caplog.at_level(logging.INFO, logger="sprigcast.app.phone_server"):
        _get(view + "/report", json.dumps(report).encode())
        _get(view + "/report", json.dumps(report).encode())  # the same again: not logged twice
        _get(view + "/report", b"not json")
    lines = [r.getMessage() for r in caplog.records if "on this PC" in r.getMessage()]
    assert lines == ["phone camera: on this PC: connection connected, video video/VP8, pictures arriving (1280x720), "
                     "sound arriving (heard by the page: running), player playing-4"]
    assert phone_server._report_line(json.dumps({"codec": "<script>x</script>", "frames": "lots"})).startswith(
        "connection -, video scriptx/script, no pictures yet")


def test_the_pop_up_shows_the_code_and_what_sprigcast_shows(tmp_path, monkeypatch):
    """User 2026-11-26: the code to enter, big, and the leaf's picture live, so what's sent is what's shown."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import phone_camera

    app = QApplication.instance() or QApplication([])
    srv = phone_server.PhoneServer(tmp_path)
    monkeypatch.setattr(phone_camera, "_server", srv)
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.20")
    srv.use(["code1"])
    asked, stopped = [], []

    class Grab:
        def __call__(self, source_id, back, raw, limit):
            asked.append((source_id, raw))
            picture = np.zeros((90, 160, 4), np.uint8)
            picture[..., 1] = picture[..., 3] = 255
            back(picture)

        def stop(self):
            stopped.append(True)

    try:
        dialog = phone_camera.PhoneDialog({"phone": "code1", "width": 1280, "height": 720}, None,
                                          source_id="browser-1", grab=Grab())
        dialog.show()
        assert dialog.pin.text().replace(" ", "") == srv.pin("code1")
        assert not dialog.forget.isVisible()
        deadline = time.monotonic() + 3
        while dialog.view.image is None and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert asked and asked[0] == ("browser-1", False)
        assert dialog.view.image is not None and dialog.view.image.pixelColor(80, 45).green() == 255
        pin = srv.pin("code1")
        with srv.lock:
            srv.pair("code1", pin)
        dialog._look()
        assert dialog.forget.isVisible()
        dialog.forget.click()
        assert not srv.paired("code1") and not dialog.forget.isVisible()
        dialog.accept()
        assert stopped
    finally:
        srv.stop()


def test_a_leaf_that_follows_the_phone_turns_with_it(server, monkeypatch):
    """User 2026-11-26: turned landscape, the leaf stayed 720x1280. The leaf's page reports the picture as it
    arrives; a leaf that follows the phone takes that shape and its places turn (the phone stays connected)."""
    from sprigcast.app import phone_camera
    from sprigcast.core.scene import SourceConfig

    monkeypatch.setattr(phone_camera, "_server", server)
    monkeypatch.setattr(phone_camera, "TURN_SETTLE_S", 0.0)
    monkeypatch.setattr(phone_camera, "_settling", {})
    view = server.view_url("code1")
    leaf = SourceConfig(id="browser-1", kind="browser", name="Phone Camera",
                        settings={**phone_camera.new_settings(vertical=True), "phone": "code1"})
    fixed = SourceConfig(id="browser-2", kind="browser", name="Phone Camera",
                         settings={**phone_camera.new_settings(vertical=True), "phone": "code1",
                                   phone_camera.FOLLOW: False})

    class Garden:
        sources = [leaf, fixed]

    assert phone_camera.turned(Garden) == []  # nothing reported yet
    _get(view + "/report", json.dumps({"width": 720, "height": 1280}).encode())
    assert phone_camera.turned(Garden) == []  # already that shape
    _get(view + "/report", json.dumps({"width": 1280, "height": 720}).encode())
    assert server.video_size("code1") == (1280, 720)
    assert phone_camera.turned(Garden) == [(leaf, (720, 1280), (1280, 720))]
    assert (leaf.settings["width"], leaf.settings["height"]) == (1280, 720)
    assert (fixed.settings["width"], fixed.settings["height"]) == (720, 1280)  # set to Portrait: stays
    assert phone_camera.turned(Garden) == []
    _get(view + "/report", json.dumps({"width": "x"}).encode())  # nonsense changes nothing
    assert server.video_size("code1") == (1280, 720)


def test_the_phone_page_sends_the_mic_unless_turned_off():
    page = phone_server.PHONE_PAGE
    assert page.index('<option value="on">On</option>') < page.index('<option value="off">Off</option>')
    assert "sprigcast-mic" in page


def test_the_phones_mic_is_heard_from_its_stream():
    """PC 2026-11-26: the phone's mic arrived at the leaf's page but the mixer heard silence: Web Audio hears a
    WebRTC stream only through createMediaStreamSource (checked end to end in Chromium with the page sound script:
    0 blocks before, sound after)."""
    page = phone_server.VIEW_PAGE
    assert "createMediaStreamSource" in page and "v.__sprigcastPlain = true" in page and "v.muted = true" in page


def test_a_turned_phone_reshapes_without_waiting_for_the_source_report():
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow

    calls = []
    win = SimpleNamespace(_turn_phone_cameras=lambda: True, _send_to_engine=lambda: calls.append("engine"),
                          _changed_later=lambda: calls.append("saved later"))
    MainWindow._phone_turn_tick(win)
    assert calls == ["engine", "saved later"]  # the new shape reaches the engine first (Hawthorn, 0.6 build 5)
    win._turn_phone_cameras = lambda: False
    MainWindow._phone_turn_tick(win)
    assert calls == ["engine", "saved later"]


def test_a_new_stream_size_wakes_the_window_at_once(tmp_path):
    """The refit runs on the first frame of the new size, not on the next quarter-second look."""
    woke = []
    server = phone_server.PhoneServer(tmp_path)
    server.on_new_size = lambda: woke.append(1)
    server.note_stream_size("nobody", (1920, 888))
    assert woke == [1]


def test_the_view_goes_blank_when_the_phone_stops_sending():
    """26r (2026-11-26): with the phone's screen off or its page closed, the leaf kept the last picture frozen.
    No new picture for STALE_MS hides it (checked in Chromium: hidden 3 s after a stream stopped)."""
    page = phone_server.VIEW_PAGE
    assert "STALE_MS = 2000" in page and 'v.style.visibility = stale ? "hidden" : "visible"' in page


def test_an_older_phone_camera_is_a_voice_too():
    """26r (2026-11-26): a Phone Camera added before new ones were marked a voice left the recording's voice track
    (named "Mic") silent."""
    from types import SimpleNamespace

    from sprigcast.app.ducking_dialog import is_voice as shown_voice
    from sprigcast.audio.mixer import is_voice, source_tracks

    old = SimpleNamespace(kind="browser", name="Phone Camera", settings={"phone": "abc", "audio_to_mixer": True})
    page = SimpleNamespace(kind="browser", name="Alerts", settings={})
    assert is_voice(old) and "voice" in source_tracks(old) and shown_voice(old.settings, old.kind)
    assert not is_voice(page) and "voice" not in source_tracks(page)
    old.settings["duck_voice"] = False  # switched off by hand: stays off
    assert not is_voice(old)


def test_a_cleared_picture_is_said_in_the_log():
    """26s (2026-11-26): the blank leaf worked, but nothing in the log said when, so the 2 s couldn't be timed."""
    import json

    assert "cleared" in phone_server._report_line(json.dumps({"cleared": True, "frames": 10}))
    assert "pictures arriving" in phone_server._report_line(json.dumps({"cleared": False, "frames": 10}))
    assert "if (stale !== cleared) { cleared = stale; report(); }" in phone_server.VIEW_PAGE


def test_the_cleared_word_waits_for_a_picture_on_this_connection():
    """26t (2026-11-26): "picture cleared" was logged as a phone connected, 62 ms before its first picture."""
    page = phone_server.VIEW_PAGE
    assert "cleared: cleared && seen" in page and "seen = cleared = false;" in page


def test_starting_the_phone_page_never_asks_the_network_for_this_pcs_name(monkeypatch):
    """HTTPServer's own bind calls socket.getfqdn, a name lookup: 1.5 s of frozen window on the user's PC
    (Dew's row 57). The page's server binds without it."""
    import socket
    from http.server import BaseHTTPRequestHandler

    from sprigcast.app import phone_server

    def asked(*_args):
        raise AssertionError("looked the PC's name up on the network")

    monkeypatch.setattr(socket, "getfqdn", asked)
    server = phone_server._Server(("127.0.0.1", 0), BaseHTTPRequestHandler)
    try:
        assert server.server_port == server.server_address[1] > 0 and server.server_name == "127.0.0.1"
    finally:
        server.server_close()


def test_a_phone_screen_leaf_is_a_phone_page_marked_screen():
    """(user 2026-12-09, Briar) + Add > Phone Screen (Wi-Fi): the same phone page as a Phone Camera, marked
    phone_kind "screen" so the companion app's Screen tab lists it; its sound isn't a mic."""
    from types import SimpleNamespace

    from sprigcast.app import phone_camera

    screen = phone_camera.new_settings(screen=True)
    camera = phone_camera.new_settings()
    assert screen["phone_kind"] == "screen" and camera["phone_kind"] == "camera"
    assert not screen["duck_voice"] and camera["duck_voice"]
    assert phone_camera.is_phone(SimpleNamespace(kind="browser", settings=screen))
    assert phone_camera.phone_kind({"phone": "x"}) == "camera"  # leaves made before: cameras
    assert phone_camera.leaf_name(screen) == "Phone Screen" and phone_camera.leaf_name(camera) == "Phone Camera"


def test_the_report_says_the_frame_rate_without_filling_the_log():
    """Maple (Mac, 0.6 build 4): the leaf's report had no frame rate to measure the iPhone's screen by."""
    line = phone_server._report_line(json.dumps({"connection": "connected", "frames": 90, "fps": 30, "dropped": 2,
                                                 "width": 592, "height": 1280, "codec": "video/VP8"}))
    assert "(592x1280, 30 fps, 2 dropped)" in line
    other = line.replace("30 fps", "29 fps")
    assert not phone_server.report_changed(other, line, 100.0, 130.0)  # only the rate: not yet
    assert phone_server.report_changed(other, line, 100.0, 100.0 + phone_server.REPORT_EVERY_S)
    assert phone_server.report_changed(other.replace("connected", "failed"), line, 100.0, 101.0)


def test_a_first_picture_is_never_reported_as_cleared():
    """Maple (Mac, 0.6 build 4): every connect logged "picture cleared" before the first picture."""
    assert "seen = true; cleared = false;" in phone_server.VIEW_PAGE


def test_a_turn_shows_one_picture_at_a_time():
    """User (Mac, 0.6 build 4): on a turn the upright and the sideways picture showed together for a moment."""
    page = phone_server.VIEW_PAGE
    assert 'v.style.opacity = held.width ? "0" : "1";' in page and 'v.style.opacity = "1";' in page


def test_an_offer_nobody_asks_for_is_said(server, caplog):
    """Maple (Mac, 0.6 build 4): the phone's offers went unanswered for good and the log only said "a phone is
    connecting". Whether the leaf's page asks for them is now in the log."""
    import logging

    phone = f"https://127.0.0.1:{server.phone_port}/phone/code1"
    view = server.view_url("code1")
    key = _pair(server)
    with caplog.at_level(logging.INFO):
        _get(phone + "/offer", b"sdp 1", key)
        _get(phone + "/offer", b"sdp 2", key)
    unheard = [r for r in caplog.records if "no leaf page is asking" in r.getMessage()]
    assert len(unheard) == 1 and "never since SprigCast started" in unheard[0].getMessage()  # said once
    caplog.clear()
    with caplog.at_level(logging.INFO):
        _get(view + "/offer?after=0")
        _get(phone + "/offer", b"sdp 3", key)
    assert "the leaf's page is listening" in caplog.text and "no leaf page is asking" not in caplog.text


def test_an_offer_sent_in_chunks_is_read_whole(server):
    """Hawthorn (iPhone app, 0.6 build 4): its offer came chunked, was read as empty, and the leftover bytes broke
    the next request with a 400."""
    import http.client

    key = _pair(server)
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    conn = http.client.HTTPSConnection("127.0.0.1", server.phone_port, context=context, timeout=5)
    conn.putrequest("POST", "/phone/code1/offer")
    conn.putheader("X-Key", key)
    conn.putheader("Transfer-Encoding", "chunked")
    conn.endheaders()
    for part in (b"v=0\r\n", b"o=- 1 2 IN IP4 127.0.0.1\r\n"):
        conn.send(b"%x\r\n%s\r\n" % (len(part), part))
    conn.send(b"0\r\n\r\n")
    reply = conn.getresponse()
    assert reply.status == 200 and json.loads(reply.read()) == {"id": 1}
    conn.close()
    assert json.loads(_get(server.view_url("code1") + "/offer?after=0")[1])["sdp"] == "v=0\r\no=- 1 2 IN IP4 127.0.0.1\r\n"


def test_the_phone_learns_what_it_may_stream_and_how_far_behind_it_is(server):
    """Hawthorn/Briar 2026-12-09: the app asks /caps before sending MPEG-TS, and /health to ease off."""
    phone = f"https://127.0.0.1:{server.phone_port}/phone/code1"
    assert _status(phone + "/caps") == 401
    key = _pair(server)
    caps = json.loads(_get(phone + "/caps", key=key)[1])
    assert caps["stream"] == ["mpegts-hevc", "mpegts-h264"] and caps["maxLongSide"] == 1920 and caps["fps"] == 60
    assert caps["kinds"] == ["screen", "camera"]  # a camera may stream straight to the engine too (Hemlock idea 1)
    assert json.loads(_get(phone + "/health", key=key)[1]) == {"behindMs": 0, "soundBehindMs": None}
    assert _status(phone + "/health") == 401
    assert _status(phone + "/stream", b"x") == 401
    assert server.stream_port("code1") is None


def _stream_to(server, key, pieces, kind=""):
    """POST a chunked stream the way the phone app does, one chunk per piece."""
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    raw = context.wrap_socket(socket.create_connection(("127.0.0.1", server.phone_port), timeout=5))
    raw.sendall(b"POST /phone/code1/stream HTTP/1.1\r\nHost: x\r\nX-Key: " + key.encode()
                + (b"\r\nX-Stream: " + kind.encode() if kind else b"") + b"\r\nTransfer-Encoding: chunked\r\n\r\n")
    for piece in pieces:
        if callable(piece):
            piece()
            continue
        raw.sendall(b"%x\r\n" % len(piece) + piece + b"\r\n")
    raw.sendall(b"0\r\n\r\n")
    reply = raw.recv(1024)
    raw.close()
    return reply


def test_the_phones_stream_reaches_the_engine_as_it_comes(server, caplog):
    caplog.set_level(logging.INFO, "sprigcast.app.phone_server")
    key = _pair(server)
    engine: list[socket.socket] = []
    got = bytearray()

    def connect():  # the engine joins once the relay exists (made by the stream's first request)
        for _ in range(50):
            if server.stream_port("code1"):
                break
            time.sleep(0.02)
        engine.append(socket.create_connection(("127.0.0.1", server.stream_port("code1")), timeout=5))
        time.sleep(0.1)

    def read_some():
        while len(got) < 3 * 188:
            got.extend(engine[0].recv(4096))

    reply = _stream_to(server, key, [b"\x47" * 188, connect, b"\x47" * 188 * 3, read_some, b"\x47" * 188])
    assert reply.startswith(b"HTTP/1.1 200") or reply.startswith(b"HTTP/1.0 200")
    assert bytes(got[:3 * 188]) == b"\x47" * 188 * 3  # the piece sent before the engine joined was dropped
    assert server.connected("code1")
    assert "a phone is streaming its picture to the engine" in caplog.text and "stopped streaming" in caplog.text
    engine[0].close()


def test_a_newer_stream_from_the_phone_takes_over():
    relay = phone_server.StreamRelay()
    try:
        old = relay.begin()
        new = relay.begin()
        assert relay.send(new, b"\x47" * 188) and not relay.send(old, b"b")
        assert relay.dropped == 188  # no engine yet: dropped, not kept
    finally:
        relay.close()


def test_a_phone_is_connected_while_its_pictures_arrive_whatever_sends_them(server):
    """Briar 2026-12-09: the companion app's screen showed in the leaf while the pop-up said "Waiting for your
    phone": the app posts no /state, so pictures arriving at the leaf's page count."""
    view = server.view_url("code1")
    report = lambda frames, **more: _get(view + "/report", json.dumps(
        {"connection": "connected", "frames": frames, "width": 720, "height": 1280, **more}).encode())
    report(0)
    assert not server.connected("code1")
    report(30)
    assert server.connected("code1")
    report(30)  # a still phone screen: no new pictures, but the link holds
    assert server.connected("code1")
    server.sessions["code1"].state = "ended"
    report(30, cleared=True)  # blanked: doesn't count
    report(60, connection="failed")
    assert not server.connected("code1")


def test_a_phone_screen_leaf_is_heard_here_but_a_camera_is_not():
    from sprigcast.app import phone_camera
    assert phone_camera.new_settings(screen=True)["monitor"] is True
    assert "monitor" not in phone_camera.new_settings()


def test_a_phone_screen_keeps_its_last_picture_while_the_link_holds(server, monkeypatch):
    """User 2026-12-09: hands off the phone for a few seconds and the PC's picture vanished (a still screen sends
    no new pictures). A Phone Screen leaf's page is told so and holds while connected."""
    from types import SimpleNamespace

    from sprigcast.app import phone_camera
    assert server.view_url("code1", True).endswith("/view/code1?screen=1")
    assert phone_camera.new_settings(screen=True)["url"].endswith("?screen=1")
    assert "screen=1" not in phone_camera.new_settings()["url"]
    assert 'get("screen") === "1"' in phone_server.VIEW_PAGE and "holdStill" in phone_server.VIEW_PAGE
    monkeypatch.setattr(phone_camera, "_server", server)
    leaf = SimpleNamespace(kind="browser", settings={"phone": "code1", phone_camera.KIND_KEY: "screen", "url": ""})
    assert phone_camera.sync(SimpleNamespace(sources=[leaf]))
    assert leaf.settings["url"] == server.view_url("code1", True)


def test_a_streamed_phone_gives_the_engine_its_own_shape(server, monkeypatch):
    """Oak 2026-12-09: the engine tells the size of the phone's /stream; the leaf takes the phone's own shape
    while it streams, and stream_live() says when it stopped (so the leaf can go back to its page)."""
    from types import SimpleNamespace

    from sprigcast.app import phone_camera
    assert not server.stream_live("code1")
    _get(server.view_url("code1") + "/offer?after=0")  # the leaf's page has asked: its session exists
    relay = server.relays["code1"] = phone_server.StreamRelay()
    relay.send(relay.begin(), b"\x47" * 188)
    assert server.stream_live("code1")
    server.note_stream_size("code1", (1080, 2340))
    assert server.video_size("code1") == (1080, 2340)
    monkeypatch.setattr(phone_camera, "_server", server)
    monkeypatch.setattr(phone_camera, "TURN_SETTLE_S", 0.0)
    monkeypatch.setattr(phone_camera, "_settling", {})
    leaf = SimpleNamespace(kind="browser", settings={"phone": "code1", "width": 1280, "height": 720,
                                                     phone_camera.FOLLOW: True})
    assert [(old, new) for _c, old, new in phone_camera.turned(SimpleNamespace(sources=[leaf]))] == \
        [((1280, 720), (590, 1280))]
    assert phone_camera.turned(SimpleNamespace(sources=[leaf])) == []  # already that shape
    relay.last -= phone_server.STREAM_LIVE_S + 1
    assert not server.stream_live("code1") and server.video_size("code1") is None
    assert phone_camera.fitted((2340, 1080)) == (1280, 590)


def test_the_engine_gets_whole_ts_packets_only(caplog):
    """Hawthorn 2026-12-09: static on the iPhone's sound. A piece cut mid-packet split AAC frames: the relay now
    passes whole 188-byte packets, carries a split one over, drops whole packets for a slow reader and says so."""
    caplog.set_level(logging.INFO, "sprigcast.app.phone_server")
    relay = phone_server.StreamRelay()
    try:
        engine = socket.create_connection(("127.0.0.1", relay.port), timeout=5)
        for _ in range(50):
            if relay._client is not None:
                break
            time.sleep(0.02)
        mine = relay.begin()
        packet = bytes([0x47]) + bytes(range(187))
        relay.send(mine, packet[:100])  # half a packet: held back
        relay.send(mine, packet[100:] + packet[:50])
        got = engine.recv(4096)
        assert got == packet and relay.dropped == 0
        engine.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        relay._client.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        big = packet * 20000  # far more than the socket holds: the reader isn't reading
        relay.send(mine, packet[50:] + big)
        assert relay.sent % 188 == 0 and relay.dropped % 188 == 0 and relay.dropped > 0
        assert "dropped" in caplog.text and "the engine didn't take it" in caplog.text
        engine.close()
    finally:
        relay.close()


def test_quick_back_and_forth_turns_refit_the_leaf_once_it_settles(server, monkeypatch):
    """User 2026-12-09 (S25): turning the phone was "chaotic": every size flip refit the leaf. The new shape now
    has to hold TURN_SETTLE_S first."""
    from sprigcast.app import phone_camera
    from sprigcast.core.scene import SourceConfig

    clock = [100.0]
    monkeypatch.setattr(phone_camera.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(phone_camera, "_server", server)
    monkeypatch.setattr(phone_camera, "_settling", {})
    monkeypatch.setattr(server, "video_size", lambda code: size[0])
    monkeypatch.setattr(server, "stream_live", lambda code: False)
    leaf = SourceConfig(id="browser-1", kind="browser", name="Phone Screen",
                        settings={**phone_camera.new_settings(vertical=True), "phone": "code1"})
    garden = type("Garden", (), {"sources": [leaf]})
    size = [(2340, 1080)]
    assert phone_camera.turned(garden) == []  # just turned: wait
    clock[0] += 0.2
    size[0] = (1080, 2340)  # turned back before it settled
    assert phone_camera.turned(garden) == []
    clock[0] += 0.2
    size[0] = (2340, 1080)
    assert phone_camera.turned(garden) == []
    clock[0] += phone_camera.TURN_SETTLE_S
    assert [(old, new) for _c, old, new in phone_camera.turned(garden)] == [((720, 1280), (1280, 720))]


def test_a_phone_leafs_sound_shows_on_the_live_sound_card(server, monkeypatch):
    """User 2026-12-09: "no sound shows in the sound area": the phone's sound reached the mix as a "Browser" sound,
    which Live keeps under More. A Phone Screen's sound sits with Game (10 dB down: it comes at full volume), a
    Phone Camera's mic with Voice; leaves made before get their home when the garden syncs."""
    from types import SimpleNamespace

    from sprigcast.app import phone_camera
    screen = phone_camera.new_settings(screen=True)
    assert screen["group"] == "Game" and screen["volume_db"] == phone_camera.SCREEN_SOUND_DB
    assert phone_camera.new_settings()["group"] == "Voice" and "volume_db" not in phone_camera.new_settings()
    monkeypatch.setattr(phone_camera, "_server", server)
    old = SimpleNamespace(kind="browser", settings={"phone": "code1", phone_camera.KIND_KEY: "screen",
                                                    "url": server.view_url("code1", True)})
    mine = SimpleNamespace(kind="browser", settings={"phone": "code1", "group": "Music",
                                                     "url": server.view_url("code1")})
    assert phone_camera.sync(SimpleNamespace(sources=[old, mine]))
    assert old.settings["group"] == "Game" and "volume_db" not in old.settings  # its level stays as set
    assert mine.settings["group"] == "Music"  # moved by hand: stays


def test_the_relay_starts_at_the_first_ts_packet_and_says_when_it_isnt_ts(caplog):
    """Dew 2026-12-09 (S25): the engine said "Invalid data found when processing input". Bytes before the first TS
    packet are dropped (and said), and a stream that isn't MPEG-TS is said with its first bytes."""
    caplog.set_level(logging.INFO, "sprigcast.app.phone_server")
    relay = phone_server.StreamRelay()
    try:
        engine = socket.create_connection(("127.0.0.1", relay.port), timeout=5)
        for _ in range(50):
            if relay._client is not None:
                break
            time.sleep(0.02)
        mine = relay.begin()
        packet = bytes([0x47]) + bytes(187)
        relay.send(mine, b"junk!" + packet[:100])
        relay.send(mine, packet[100:] + packet * 3)
        got = b""
        while len(got) < 4 * 188:
            got += engine.recv(4096)
        assert got == packet * 4 and "5 bytes before its first TS packet" in caplog.text
        other = relay.begin()
        for _ in range(20):
            relay.send(other, b"\x00\x00\x00\x01\x67" + bytes(4000))  # raw H.264, not TS
        assert "isn't MPEG-TS" in caplog.text and "00 00 00 01 67" in caplog.text
        engine.close()
    finally:
        relay.close()


def test_a_streamed_phone_turns_the_leaf_at_once(server, monkeypatch):
    """Maple 2026-12-09 (build 5, iPhone direct): the box turned 0.5-0.8 s after the picture, showing the new picture
    squeezed into the old box. The engine's size is a real turn, not a page flicker: no settling wait."""
    from types import SimpleNamespace

    from sprigcast.app import phone_camera
    monkeypatch.setattr(phone_camera, "_server", server)
    monkeypatch.setattr(phone_camera, "_settling", {})
    monkeypatch.setattr(server, "stream_live", lambda code: True)
    monkeypatch.setattr(server, "video_size", lambda code: (1920, 888))
    leaf = SimpleNamespace(kind="browser", settings={"phone": "code1", "width": 592, "height": 1280,
                                                     phone_camera.FOLLOW: True})
    assert [(old, new) for _c, old, new in phone_camera.turned(SimpleNamespace(sources=[leaf]))] == \
        [((592, 1280), (1280, 592))]


@pytest.mark.parametrize(("path", "status"), [("code1", 401), ("nobody", 404)])
def test_a_refused_stream_reads_its_answer_not_a_reset(server, path, status):
    """Hawthorn 0.6 build 5: the iPhone's first stream got a reset 8 ms after connecting, never the 401/404, because
    the answer was sent and the connection closed with the phone's video still unread."""
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    raw = socket.create_connection(("127.0.0.1", server.phone_port), timeout=5)
    conn = context.wrap_socket(raw, server_hostname="127.0.0.1")
    conn.sendall(f"POST /phone/{path}/stream HTTP/1.1\r\nHost: x\r\nX-Key: old\r\n"
                 "Transfer-Encoding: chunked\r\n\r\n".encode())
    piece = b"\x47" + bytes(187)
    for _ in range(200):  # ~37 KB of video already on its way, as a phone sends before reading anything
        conn.sendall(b"%x\r\n%s\r\n" % (len(piece), piece))
    reply = b""
    while b"\r\n" not in reply:
        more = conn.recv(4096)
        assert more, "closed with no answer"
        reply += more
    assert reply.startswith(f"HTTP/1.0 {status}".encode()) or reply.startswith(f"HTTP/1.1 {status}".encode())
    conn.close()


def test_a_phone_turned_away_on_signalling_is_logged_once_a_minute(server, caplog):
    """Hawthorn, Mac 0.6 build 5: after a reset the phone looped against a gone leaf with nothing in the log."""
    import logging
    import urllib.error

    base = f"https://127.0.0.1:{server.phone_port}/phone"
    with caplog.at_level(logging.INFO, logger=phone_server.log.name):
        for _ in range(3):
            with pytest.raises(urllib.error.HTTPError) as gone:
                _get(base + "/gonecode/answer?id=1", key="k")
            assert gone.value.code == 404
            with pytest.raises(urllib.error.HTTPError) as unpaired:
                _get(base + "/code1/offer", b"sdp", key="wrong")
            assert unpaired.value.code == 401
    lines = [r.getMessage() for r in caplog.records if "turned away" in r.getMessage()]
    assert len(lines) == 2  # one each, not one per request
    assert any("(code gone…) was turned away (404)" in line for line in lines)
    assert any("offer (code code…) was turned away (401)" in line for line in lines)
    assert not any("gonecode" in line for line in lines)  # only the code's start


def test_a_phones_camera_streams_to_the_engine_like_its_screen(server, caplog):
    """Hemlock idea 1 (user 2026-12-10): the companion sends its camera as MPEG-TS too (X-Stream: camera), and the
    Phone Camera leaf's player reads it the same way, before any WebRTC page."""
    caplog.set_level(logging.INFO, "sprigcast.app.phone_server")
    key = _pair(server)
    reply = _stream_to(server, key, [b"\x47" * 188], kind="Camera")
    assert reply.startswith(b"HTTP/1.1 200") or reply.startswith(b"HTTP/1.0 200")
    assert server.relays["code1"].kind == "camera" and server.stream_port("code1")
    assert "streaming its camera to the engine" in caplog.text
    _stream_to(server, key, [b"\x47" * 188], kind="hologram")  # anything else: said plainly
    assert server.relays["code1"].kind == "picture"


# Phone link (user "All" 2026-12-10, /mnt/project-files/root/phone-link-protocol.md) ------------------------------


def test_the_port_certificate_and_pc_id_stay_the_same_from_run_to_run(tmp_path, monkeypatch):
    """A linked phone finds the PC where it was: same port, same certificate (the apps pin it) even when the home
    address changed, same pcId."""
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.20")
    first = phone_server.PhoneServer(tmp_path)
    first.start()
    port, fp, pc = first.phone_port, first.fingerprint(), first.pc_id()
    first.stop()
    assert len(fp) == 64 and re.fullmatch(r"[0-9a-f]{16}", pc)
    assert first.qr_url("code1").endswith(f"/phone/code1#fp={fp}") and "#" not in first.phone_url("code1")
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.77")  # the router gave a new address
    for _ in range(100):  # (the old listener closes on a thread of its own)
        try:
            socket.create_server(("0.0.0.0", port)).close()
            break
        except OSError:
            time.sleep(0.05)
    again = phone_server.PhoneServer(tmp_path)
    again.start()
    try:
        assert again.fingerprint() == fp and again.pc_id() == pc
        assert again.phone_port == port  # the same port as last time
        assert json.loads((tmp_path / "phone.json").read_text("utf-8"))["port"] == again.phone_port
    finally:
        again.stop()


def test_the_engine_opening_a_phone_stream_asks_the_phone_for_a_keyframe(monkeypatch):
    told = []
    srv = phone_server.PhoneServer(Path(tempfile.mkdtemp()))
    srv.on_event = lambda name, data: told.append((name, data))
    with srv.lock:
        relay = srv.relay("code1")
    try:
        for _ in range(2):  # the engine opens it twice in a row: one keyframe asked for (at most one a second)
            socket.create_connection(("127.0.0.1", relay.port), timeout=5).close()
        for _ in range(50):
            if told:
                break
            time.sleep(0.02)
        time.sleep(0.1)
        assert told == [("phone.keyframe", {"code": "code1"})]
    finally:
        relay.close()


def test_a_phone_hears_how_far_behind_the_pc_is_without_asking(server, monkeypatch):
    told = []
    server.on_event = lambda name, data: told.append((name, data))
    monkeypatch.setattr(phone_server, "HEALTH_EVERY_S", 0.0)
    key = _pair(server)
    behind = iter([250, 0, 0])
    monkeypatch.setattr(phone_server.StreamRelay, "behind_ms", lambda self: next(behind, 0))
    _stream_to(server, key, [b"\x47" * 188, b"\x47" * 188, b"\x47" * 188, b"\x47" * 188])
    health = [d for n, d in told if n == "phone.health"]
    assert health == [{"code": "code1", "behindMs": 250, "soundBehindMs": None},
                      {"code": "code1", "behindMs": 0, "soundBehindMs": None}]  # then quiet


def _ts(pid: int, payload: bytes, start: bool = False, random_access: bool = False) -> bytes:
    """One 188-byte TS packet (padded with an adaptation field when the payload is short)."""
    room = 184
    if random_access or len(payload) < room:
        fill = room - len(payload) - 2  # adaptation field: its length byte and flags byte, then stuffing
        head = bytes([0x47, (0x40 if start else 0) | pid >> 8, pid & 0xFF, 0x30])
        return head + bytes([1 + fill, 0x40 if random_access else 0]) + b"\xff" * fill + payload
    return bytes([0x47, (0x40 if start else 0) | pid >> 8, pid & 0xFF, 0x10]) + payload[:room]


def _pes(stream_id: int, pts: int, es: bytes) -> bytes:
    b = bytes([0x21 | ((pts >> 29) & 0x0E), (pts >> 22) & 0xFF, 0x01 | ((pts >> 14) & 0xFE), (pts >> 7) & 0xFF,
               0x01 | ((pts << 1) & 0xFE)])
    return b"\x00\x00\x01" + bytes([stream_id, 0, 0, 0x80, 0x80, 5]) + b + es


def _pmt(video_pid: int, stream_type: int) -> bytes:
    streams = bytes([stream_type, 0xE0 | video_pid >> 8, video_pid & 0xFF, 0xF0, 0])
    streams += bytes([0x0F, 0xE1, 0x01, 0xF0, 0])  # AAC on 0x101
    body = bytes([0, 1, 0xC1, 0, 0, 0xE1, 0x00, 0xF0, 0]) + streams + b"\0\0\0\0"
    table = bytes([0x02, 0xB0 | (len(body) >> 8), len(body) & 0xFF]) + body
    return _ts(0x1000, b"\x00" + table, start=True)


def test_after_a_dropout_the_picture_starts_again_at_a_keyframe(caplog):
    """Relay list (c), user "All" 2026-12-10: after the engine missed part of the picture, the picture's packets
    wait for the next keyframe (sound goes on) instead of smearing until then, and the phone is asked for one."""
    caplog.set_level(logging.INFO, "sprigcast.app.phone_server")
    asked = []
    relay = phone_server.StreamRelay(on_open=lambda: asked.append(1))
    try:
        mine = relay.begin()
        idr = _ts(0x100, _pes(0xE0, 9000, b"\x00\x00\x00\x01\x09\xf0\x00\x00\x00\x01\x67\x42" + b"\0" * 20), start=True)
        p_frame = _ts(0x100, _pes(0xE0, 12000, b"\x00\x00\x00\x01\x09\xf0\x00\x00\x00\x01\x41\x9a" + b"\0" * 20),
                      start=True)
        more = _ts(0x100, b"\x11" * 184)
        sound = _ts(0x101, _pes(0xC0, 9000, b"\xff\xf1" + b"\0" * 20), start=True)
        assert all(len(p) == 188 for p in (idr, p_frame, more, sound))
        relay.send(mine, _pmt(0x100, 0x1B) + idr)
        assert relay.video_pid == 0x100 and relay.hevc is False
        relay._skip_until = time.monotonic() + phone_server.SKIP_FOR_S  # (as a dropout sets it)
        data, n = relay._look_through(p_frame + more + sound + idr + more, 5 * 188, time.monotonic())
        assert data == sound + idr + more and n == 3 * 188  # the damaged picture left out, sound kept
        assert relay._skip_until == 0.0 and relay.skipped == 2 * 188
        assert "starts again at a keyframe" in caplog.text
        relay._skip_until = time.monotonic() - 1  # no keyframe in time: the picture goes on as it is
        data, n = relay._look_through(p_frame, 188, time.monotonic())
        assert data == p_frame and relay._skip_until == 0.0
    finally:
        relay.close()


def test_keyframes_are_found_in_hevc_too():
    hevc_idr = _ts(0x100, _pes(0xE0, 0, b"\x00\x00\x00\x01\x40\x01\x0c" + b"\0" * 20), start=True)  # VPS
    hevc_p = _ts(0x100, _pes(0xE0, 0, b"\x00\x00\x00\x01\x02\x01\xd0" + b"\0" * 20), start=True)  # TRAIL_R
    h264_p = _ts(0x100, _pes(0xE0, 0, b"\x00\x00\x00\x01\x41\x9a" + b"\0" * 20), start=True)
    assert phone_server.starts_keyframe(hevc_idr, True) and not phone_server.starts_keyframe(hevc_p, True)
    assert not phone_server.starts_keyframe(h264_p, False) and not phone_server.starts_keyframe(h264_p, None)
    assert phone_server.pmt_video(_pmt(0x100, 0x24)) == (0x100, True)
    assert phone_server.starts_keyframe(_ts(0x100, b"\0" * 10, start=True, random_access=True), None)
    assert phone_server.pes_start(_ts(0x101, _pes(0xC0, 123456, b"x"), start=True)) == (0x101, 0xC0, 123456)


def test_sound_behind_and_a_paused_camera():
    """Relay list (b)/(d): phone.health says how far the sound arrives behind the picture; a camera stream that
    goes quiet while still open is paused on the phone (a screen isn't: it sends nothing while it doesn't change)."""
    relay = phone_server.StreamRelay()
    try:
        mine = relay.begin()
        now = time.monotonic()
        relay._times = {"video": (90000 * 10, now), "audio": (90000 * 10 - 27000, now)}  # sound 300 ms older
        assert relay.sound_behind_ms() == 300
        relay._times["audio"] = (90000 * 10, now - 5)
        assert relay.sound_behind_ms() is None  # not heard lately: not known
        relay.send(mine, _ts(0x100, b"\0" * 184))
        relay.open, relay.kind = 1, "camera"
        assert not relay.paused()
        relay.last -= phone_server.PAUSED_AFTER_S + 0.1
        assert relay.paused()
        relay.kind = "screen"
        assert not relay.paused()
    finally:
        relay.close()


def test_the_pop_up_says_when_windows_firewall_keeps_phones_out(tmp_path, monkeypatch):
    """Phone link list (user "All" 2026-12-10): a closed "Allow access?" box or a Public network kept phones out
    with no word why. The pop-up says which, with the one-click fix; a phone that connects hides it."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import firewall, phone_camera, reach_note

    app = QApplication.instance() or QApplication([])
    srv = phone_server.PhoneServer(tmp_path)
    monkeypatch.setattr(phone_camera, "_server", srv)
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.20")
    srv.use(["code1"])
    allowed = []
    monkeypatch.setattr(firewall, "allow", lambda ports: allowed.append(list(ports)) or True)
    monkeypatch.setattr(phone_server, "vpn_on", lambda: False)
    monkeypatch.setattr(reach_note, "look_after", lambda: firewall.Verdict(allowed=True))

    class Grab:
        def __call__(self, source_id, back, raw, limit):
            pass

        def stop(self):
            pass

    try:
        dialog = phone_camera.PhoneDialog({"phone": "code1", "width": 1280, "height": 720}, None,
                                          source_id="browser-1", grab=Grab())
        dialog.show()
        dialog.reach.verdict = firewall.Verdict(blocked=True)
        dialog.reach.refresh(False)
        app.processEvents()
        assert dialog.reach.isVisible() and "Windows Firewall" in dialog.reach.words.text()
        assert dialog.reach.fix.text() == "Allow phones"
        import os
        shots = os.environ.get("SPRIGCAST_SHOTS")
        if shots:
            dialog.grab().save(os.path.join(shots, "phone-firewall-note.png"))
        dialog.reach.refresh(True)  # a phone got through: nothing to say
        assert not dialog.reach.isVisible()
        dialog.reach.refresh(False)
        dialog.reach.fix.click()
        assert allowed and allowed[0][0] == srv.phone_port
        assert not dialog.reach.fix.isVisible()
        dialog.reach.verdict = firewall.Verdict(public=True, allowed=False)
        dialog.reach.refresh(False)
        assert "Public" in dialog.reach.words.text() and dialog.reach.fix.text() == "Open network settings"
        dialog.reach.verdict, dialog.reach.vpn = firewall.Verdict(off=True), True
        dialog.reach.refresh(False)  # the firewall is off (Red, 2026-12-22): a VPN here is worth a word
        assert "VPN" in dialog.reach.words.text() and not dialog.reach.fix.isVisible()
        dialog.reach.vpn = False
        dialog.reach.refresh(False)
        assert not dialog.reach.isVisible()
        dialog.accept()
    finally:
        srv.stop()


def _health(**kw):
    h = {"live": True, "fps": 30.0, "pictures": 100, "shown": 100, "since_picture_ms": 30.0, "sound": True,
         "sound_waiting_ms": 0.0, "cushion_ms": 80.0, "sound_ran_dry": 0, "sound_behind_ms": 40.0}
    h.update(kw)
    return h


def test_the_health_line_says_what_was_measured():
    """Phone link list (user "All" 2026-12-10): "Live · 30 fps · 80 ms · sound on", only from what the engine
    measured."""
    from sprigcast.sources import phone_stream

    assert phone_stream.health_words(_health()) == "Live · 30 fps · 80 ms · sound on"
    assert phone_stream.health_words(_health(sound=False)) == "Live · 30 fps · 80 ms · no sound"
    assert phone_stream.health_words(_health(sound_behind_ms=150.0)) == "Live · 30 fps · 80 ms · sound 150 ms late"
    assert phone_stream.health_words(_health(sound_behind_ms=None)) == "Live · 30 fps · 80 ms · sound on"
    assert phone_stream.health_words(_health(since_picture_ms=3500.0)) == "No picture for 3 s"
    assert phone_stream.health_words(_health(live=False)) == "Waiting for the phone's first picture"
    assert phone_stream.health_words(None) == ""


def test_test_phone_checks_picture_sound_sync_and_turning(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import phone_camera
    from sprigcast.sources import phone_stream

    test = phone_stream.PhoneTest()
    for i in range(16):
        test.take(_health(sound_ran_dry=0), (1280, 720) if i < 8 else (720, 1280))
    assert test.lines() == [(True, "Picture: 30 fps, smooth"), (True, "Sound: coming"),
                            (True, "Sync: sound and picture in step (40 ms)"),
                            (True, "Turning: the picture turned with the phone")]
    test = phone_stream.PhoneTest()
    test.take(_health(fps=12.0, sound=False), (1280, 720))
    test.take(_health(fps=12.0, sound=False), (1280, 720))
    lines = test.lines()
    assert not lines[0][0] and "choppy" in lines[0][1] and lines[1] == (False, "Sound: none came (is the app's sound on?)")
    assert lines[2][0] is None and "not tried" in lines[2][1]
    test = phone_stream.PhoneTest()
    test.take(_health(sound_ran_dry=1, sound_behind_ms=-200.0, since_picture_ms=900.0), None)
    test.take(_health(sound_ran_dry=4, sound_behind_ms=-200.0), None)
    lines = test.lines()
    assert "stopped for 900 ms" in lines[0][1] and lines[1] == (False, "Sound: coming, but ran out 3 times (gaps you may hear)")
    assert lines[2] == (False, "Sync: sound 200 ms early")
    assert phone_stream.PhoneTest().lines() == [(False, "Picture: none came from the phone")]

    # The pop-up: the health line, the button, the result
    app = QApplication.instance() or QApplication([])
    srv = phone_server.PhoneServer(tmp_path)
    monkeypatch.setattr(phone_camera, "_server", srv)
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.20")
    monkeypatch.setattr(srv, "connected", lambda code: True)
    srv.use(["code1"])

    class Player:
        def live_health(self):
            return _health()

    stream = types.SimpleNamespace(player=Player(), size=(1280, 720))
    monkeypatch.setitem(phone_stream._open, "browser-1", stream)

    class Grab:
        def __call__(self, source_id, back, raw, limit):
            pass

        def stop(self):
            pass

    try:
        dialog = phone_camera.PhoneDialog({"phone": "code1", "width": 1280, "height": 720}, None,
                                          source_id="browser-1", grab=Grab())
        dialog.show()
        assert dialog.status.text() == "Live · 30 fps · 80 ms · sound on" and dialog.test.isVisible()
        monkeypatch.setattr(phone_camera, "TEST_S", 0.0)
        dialog._start_test()
        assert not dialog.test.isVisible()
        dialog._test_tick()
        assert dialog._test is None and "Picture: 30 fps, smooth" in dialog.result.text()
        assert dialog.test.isVisible()
        import os
        shots = os.environ.get("SPRIGCAST_SHOTS")
        if shots:
            app.processEvents()
            dialog.grab().save(os.path.join(shots, "phone-test-result.png"))
        dialog.accept()
    finally:
        srv.stop()


def test_a_stream_nobody_reads_is_stopped_and_the_phone_tries_again_later(server, monkeypatch, caplog):
    """Dew's PC, build 9: a phone sent 79 MB to nobody for 13 minutes after SprigCast restarted. With nothing in
    the engine reading, the stream ends with 503 + Retry-After, and new ones are turned away until a reader comes."""
    caplog.set_level(logging.INFO, "sprigcast.app.phone_server")
    key = _pair(server)
    monkeypatch.setattr(phone_server, "NO_READER_STOP_S", 0.2)

    def wait():
        time.sleep(0.3)

    reply = _stream_to(server, key, [b"\x47" * 188, wait, b"\x47" * 188])
    assert reply.split(b"\r\n")[0].endswith(b"503 Service Unavailable") and b"Retry-After: 15" in reply
    assert "nothing has read the phone's picture" in caplog.text
    again = _stream_to(server, key, [b"\x47" * 188])  # still nobody: turned away at once
    assert b" 503 " in again.split(b"\r\n")[0]
    engine = socket.create_connection(("127.0.0.1", server.stream_port("code1")), timeout=5)
    for _ in range(50):  # the engine reads now: the next try streams
        if server.relays["code1"].unread_s() == 0:
            break
        time.sleep(0.02)
    ok = _stream_to(server, key, [b"\x47" * 188])
    assert b" 200 " in ok.split(b"\r\n")[0]
    engine.close()


def test_a_call_from_anywhere_reads_sending_not_waiting(tmp_path, monkeypatch):
    # user 2026-12-22 ("ease of use"): mid-call from anywhere the card said "Waiting for your phone"
    import sys
    import types

    from PySide6.QtWidgets import QApplication

    from sprigcast.app import phone_camera, phone_server

    QApplication.instance() or QApplication([])
    srv = phone_server.PhoneServer(tmp_path)
    monkeypatch.setattr(phone_camera, "_server", srv)
    monkeypatch.setattr(phone_server, "lan_address", lambda: "192.168.1.20")
    srv.use(["code1"])
    away = types.SimpleNamespace(in_use={}, state=lambda code: {"on": True, "room": "", "state": "watching"})
    monkeypatch.setitem(sys.modules, "sprigcast.app.phone_away",
                        types.SimpleNamespace(_away=away, away=lambda: away, state_words=lambda state: state))

    class Grab:
        def __call__(self, source_id, back, raw, limit):
            back(None)

        def stop(self):
            pass

    try:
        dialog = phone_camera.PhoneDialog({"phone": "code1", "width": 1280, "height": 720}, None,
                                          source_id="browser-1", grab=Grab())
        dialog._look()
        assert dialog.status.text() == "Waiting for your phone"
        away.in_use["code1"] = 0
        dialog._look()
        assert dialog.status.text() == "Sending from anywhere"
        dialog.accept()
    finally:
        srv.stop()


def test_a_phone_leaf_off_air_says_where_its_sound_plays():
    """(user 2026-12-23, iPhone on the Mac: "the mic does not transfer") a phone leaf only in a bloom that isn't on air
    is left out of the mix; its line says where it plays instead of "sound on"."""
    from sprigcast.app.phone_camera import quiet_words
    from sprigcast.core.scene import Canvas, Scene, SceneCollection, SceneItem, SourceConfig

    col = SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        scenes=[Scene(id="soon", name="Starting Soon", canvas="horizontal"),
                Scene(id="phone", name="T Phone", canvas="horizontal", items=[SceneItem(source="cam")])],
        sources=[SourceConfig(id="cam", kind="phone_camera", name="iPhone", settings={})],
        active_scenes={"horizontal": "soon"})
    assert quiet_words(col, "cam") == "sound plays when T Phone is on air"
    col.active_scenes["horizontal"] = "phone"
    assert quiet_words(col, "cam") == ""
    assert quiet_words(None, "cam") == ""
