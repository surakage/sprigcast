"""Camera From Anywhere (user 2026-12-20, Briar's thread: "lets use guest link to send the camera"): a paired
phone's camera reaches SprigCast off home Wi-Fi through the guest link's phone room."""

import base64
import hashlib
import hmac
import io
import json
import time
import urllib.error

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWebSockets import QWebSocketProtocol
from test_control_api import FakeHost, _collection, _qt

from sprigcast.app import phone_away


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class _Reply(io.BytesIO):
    def __init__(self, status, body):
        super().__init__(json.dumps(body).encode())
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Worker:
    """The guest link Worker's phone-room calls, as the PC makes them."""

    def __init__(self):
        self.calls = []
        self.room_status = 200
        self.here = True
        self.down = False

    def __call__(self, request, timeout=None):
        body = json.loads(request.data) if request.data else None
        self.calls.append((request.get_method(), request.full_url, body, request.get_header("X-host-key")))
        if self.down:
            raise urllib.error.URLError("no route")
        if request.full_url.endswith("/v1/phone-rooms"):
            if self.room_status != 200:
                raise urllib.error.HTTPError(request.full_url, self.room_status, "", {}, io.BytesIO(b'{"error":"taken"}'))
            return _Reply(200, {"room": body["id"], "stun": "stun:x", "life_s": 1209600, "renewed": False})
        if request.get_method() == "GET":
            return _Reply(200, {"state": "connected" if self.here else "left", "here": self.here})
        return _Reply(200, {"ok": True})


class _Socket(QObject):
    connected = Signal()
    disconnected = Signal()
    textMessageReceived = Signal(str)
    made: list = []  # noqa: RUF012

    def __init__(self):
        super().__init__()
        self.sent = []
        self.url = ""
        self.code = 1000
        _Socket.made.append(self)

    def open(self, url):
        self.url = url.toString()

    def sendTextMessage(self, text):
        self.sent.append(text)

    def close(self):
        pass

    def closeCode(self):
        return QWebSocketProtocol.CloseCode(self.code)  # as the real socket answers: an enum int() refuses

    def drop(self, code):
        self.code = code
        self.disconnected.emit()


def _until(check, seconds=3.0):
    from PySide6.QtWidgets import QApplication

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        if check():
            return True
        time.sleep(0.01)
    return False


def _away():
    _qt()
    _Socket.made = []
    worker = _Worker()
    away = phone_away.Away(opener=worker, server="https://guest.test", socket_factory=_Socket, store={})
    return away, worker


def test_both_sides_make_the_same_names_from_the_secret():
    secret = bytes(range(32))
    n = phone_away.names(secret)
    room = _b64u(hmac.new(secret, b"room", hashlib.sha256).digest())[:16]
    assert n.room == room and len(n.room) == 16
    assert n.host_key == _b64u(hmac.new(secret, b"host", hashlib.sha256).digest()) and len(n.host_key) == 43
    assert n.pass_ == _b64u(hmac.new(secret, b"pass", hashlib.sha256).digest())
    assert n.pass_hash == hashlib.sha256(n.pass_.encode()).hexdigest() and len(n.pass_hash) == 64
    assert n.host_url("https://g") == f"https://g/h#{room}.{n.host_key}"
    assert phone_away.from_b64u(phone_away.b64u(secret)) == secret


def test_the_switch_makes_the_room_watches_it_and_shows_the_call():
    away, worker = _away()
    first = away.turn_on("abc123")
    again = away.turn_on("abc123")
    assert first["on"] and first["secret"] == again["secret"]  # the same secret while it stays on
    secret = phone_away.from_b64u(first["secret"])
    n = phone_away.names(secret)
    assert first["room"] == n.room and len(secret) == 32
    assert _until(lambda: _Socket.made)
    made = next(c for c in worker.calls if c[1].endswith("/v1/phone-rooms"))
    assert made[2] == {"id": n.room, "hostKey": n.host_key, "passHash": n.pass_hash}
    socket = _Socket.made[-1]
    assert socket.url == f"wss://guest.test/v1/room/{n.room}?role=watch"  # the key isn't in the address
    socket.connected.emit()
    assert json.loads(socket.sent[0]) == {"type": "key", "key": n.host_key}
    assert away.state("abc123")["state"] == "connecting"
    socket.textMessageReceived.emit('{"type":"hello"}')
    assert away.state("abc123") == {"on": True, "room": n.room, "state": "watching"}
    changed = []
    away.leaf_changed.connect(changed.append)
    settings = {"phone": "abc123", "url": "http://127.0.0.1:1/view/abc123"}
    socket.textMessageReceived.emit('{"type":"knock","name":"Pixel"}')
    assert changed == ["abc123"] and away.state("abc123")["state"] == "in use"
    assert phone_away.leaf_url({**settings, "away": True}) == settings["url"]  # (not the module's own Away)
    old, phone_away._away = phone_away._away, away
    try:
        assert phone_away.leaf_url({**settings, "away": True}) == n.host_url("https://guest.test")
        assert phone_away.leaf_url(settings) == settings["url"]
    finally:
        phone_away._away = old
    # the phone leaves the call: two reads without it and the leaf shows its own page again
    worker.here = False
    away._read_calls()
    _until(lambda: not away._reading)
    assert "abc123" in away.in_use
    away._read_calls()
    _until(lambda: not away._reading)
    assert "abc123" not in away.in_use and changed == ["abc123", "abc123"]
    assert away.state("abc123")["state"] == "watching"
    away.turn_off("abc123")
    assert away.state("abc123") == {"on": False, "room": "", "state": "off"} and away._store == {}
    assert _until(lambda: any(c[0] == "DELETE" for c in worker.calls))
    delete = next(c for c in worker.calls if c[0] == "DELETE")
    assert delete[1] == f"https://guest.test/v1/rooms/{n.room}" and delete[3] == n.host_key


def test_a_phone_home_again_shows_its_own_page():
    away, _ = _away()
    away.turn_on("abc123")
    assert _until(lambda: _Socket.made)
    _Socket.made[-1].textMessageReceived.emit('{"type":"knock","name":""}')
    assert "abc123" in away.in_use
    away.is_home = lambda code: True
    away._read_calls()
    assert "abc123" not in away.in_use
    away.close()


@pytest.mark.parametrize(("code", "state"), [(4409, "taken over"), (4403, "pair again"), (4404, "pair again")])
def test_a_refusing_room_says_why_and_stops_trying(code, state):
    away, _ = _away()
    away.turn_on("abc123")
    assert _until(lambda: _Socket.made)
    _Socket.made[-1].drop(code)
    assert away.state("abc123")["state"] == state
    assert not away.watches["abc123"]._retry.isActive()
    away.close()


def test_no_internet_and_a_room_held_by_another_key():
    away, worker = _away()
    worker.down = True
    away.turn_on("abc123")
    assert _until(lambda: away.state("abc123")["state"] == "no internet")
    assert away.watches["abc123"]._retry.isActive()  # tries again (2 s, doubling to 5 min)
    away.close()
    away, worker = _away()
    worker.room_status = 409
    away.turn_on("abc123")
    assert _until(lambda: away.state("abc123")["state"] == "pair again")
    away.close()


def test_a_dropped_watch_tries_again_and_an_old_socket_is_ignored():
    away, _ = _away()
    away.turn_on("abc123")
    assert _until(lambda: _Socket.made)
    old = _Socket.made[-1]
    old.textMessageReceived.emit('{"type":"hello"}')
    old.drop(1006)
    watch = away.watches["abc123"]
    assert watch.state == "connecting" and watch._retry.isActive() and watch.socket is None
    old.drop(4409)  # one already let go: nothing
    assert watch.state == "connecting"
    away.close()


def test_a_leaf_not_in_this_garden_is_only_not_watched():
    # another garden (or a leaf deleted and maybe undone): the room stays for the phone, the switch stays on
    away, worker = _away()
    away.turn_on("abc123")
    away.sync(["other"])
    assert "abc123" not in away.watches and "abc123" in away._store
    assert not any(method == "DELETE" for method, *_ in worker.calls)
    away.sync(["abc123"])  # back in its garden: watched again, same room
    assert "abc123" in away.watches
    away.turn_off("abc123")  # only the switch (or forgetting the phone) ends it
    assert away._store == {}
    away.close()


def test_a_status_read_that_throws_still_lets_the_leaf_go_back(monkeypatch):
    import http.client

    away, _ = _away()
    away.turn_on("abc123")
    away._knocked("abc123", "Pixel")
    monkeypatch.setattr(phone_away.guest, "state", lambda *a, **k: (_ for _ in ()).throw(http.client.BadStatusLine("x")))
    away._read_calls()
    assert _until(lambda: not away._reading)
    away.close()


def test_a_watch_cut_soon_after_hello_keeps_backing_off_and_a_silent_one_is_let_go():
    away, _ = _away()
    away.turn_on("abc123")
    assert _until(lambda: _Socket.made)
    watch = away.watches["abc123"]
    def cut(sock):  # (the watch lets go of a socket's signals when it closes, so call it straight)
        watch.socket = sock
        watch._text(sock, '{"type":"hello"}')
        sock.code = 1006
        watch._closed(sock)
        watch._retry.stop()

    for _ in range(3):  # hello, then cut at once: the wait doubles instead of starting over at 2 s
        cut(_Socket())
    assert watch._wait > phone_away.FIRST_WAIT_S * 4
    # a socket that stayed up a while starts it over
    sock = _Socket()
    watch.socket = sock
    watch._text(sock, '{"type":"hello"}')
    watch._up_at -= 3 * phone_away.PING_S
    sock.code = 1006
    watch._closed(sock)
    watch._retry.stop()
    assert watch._wait == phone_away.FIRST_WAIT_S * 2  # (doubled once by the retry just made)
    # no answer for two pings: let go and tried again
    sock = _Socket()
    watch.socket = sock
    watch._pong_at = time.monotonic() - 3 * phone_away.PING_S
    watch._send_ping()
    assert watch.socket is None and watch._retry.isActive() and "ping" not in sock.sent
    away.close()


def test_forgetting_the_phone_ends_camera_from_anywhere(monkeypatch):
    away, worker = _away()
    monkeypatch.setattr(phone_away, "_away", away)
    away.turn_on("abc123")
    phone_away.forget_phone("abc123")
    assert away._store == {} and "abc123" not in away.watches
    assert _until(lambda: any(method == "DELETE" for method, *_ in worker.calls))
    away.close()


def test_the_first_switch_on_tells_the_window(monkeypatch):
    monkeypatch.setattr(phone_away, "_away", None)
    told = []
    monkeypatch.setattr(phone_away, "on_made", told.append)
    made = phone_away.away()
    assert told == [made] and phone_away.away() is made and len(told) == 1
    made.close()


def test_the_page_opens_the_call_only_while_it_is_on(monkeypatch):
    from sprigcast.sources.browser import _opened

    plain = {"url": "https://example.com"}
    assert _opened(plain) == plain
    phone = {"phone": "abc123", "url": "http://127.0.0.1:1/view/abc123", "away": True}
    monkeypatch.setattr(phone_away, "leaf_url", lambda s: "https://guest/h#room.key")
    assert _opened(phone)["url"] == "https://guest/h#room.key" and phone["url"].startswith("http://127")


def test_the_api_switch_is_home_only_and_camera_only(monkeypatch, tmp_path):
    from sprigcast.control.native import ApiError, NativeApi
    from sprigcast.control.who import asking
    from sprigcast.core.scene import SourceConfig

    away, _ = _away()
    monkeypatch.setattr(phone_away, "_away", away)
    host = FakeHost(_collection())
    host.collection.sources.append(SourceConfig(id="phone-1", name="Phone Cam", kind="browser",
                                                settings={"phone": "abc123", "url": ""}))
    host.collection.sources.append(SourceConfig(id="phone-2", name="Phone Screen", kind="browser",
                                                settings={"phone": "scr456", "url": "", "phone_kind": "screen"}))
    api = NativeApi(host)
    with pytest.raises(ApiError) as info:
        api.run("phone.away", {"code": "abc123", "on": True})  # address not known: not home
    assert info.value.code == "not_allowed"
    with asking("phone", peer="8.8.8.8"), pytest.raises(ApiError):
        api.run("phone.away", {"code": "abc123", "on": True})
    with asking("phone", peer="192.168.1.20"):
        with pytest.raises(ApiError):
            api.run("phone.away", {"code": "scr456", "on": True})
        got = api.run("phone.away", {"code": "abc123", "on": True})
        assert got["on"] and len(phone_away.from_b64u(got["secret"])) == 32
        assert api.run("phone.away", {"code": "abc123", "on": True})["secret"] == got["secret"]
    from sprigcast.app import phone_camera
    from sprigcast.app.phone_server import PhoneServer

    monkeypatch.setattr(phone_camera, "_server", PhoneServer(tmp_path))
    cams = {c["code"]: c for c in api.run("phone.cameras", {})["cameras"]}
    assert cams["abc123"]["away"]["on"] and cams["abc123"]["away"]["room"] == got["room"]
    assert "away" not in cams["scr456"]
    with asking("phone", peer="::ffff:127.0.0.1"):
        assert api.run("phone.away", {"code": "abc123", "on": False}) == {"on": False}
    assert api.run("phone.cameras", {})["cameras"][0]["away"] == {"on": False, "room": "", "state": "off"}
    away.close()


def test_the_window_points_the_leaf_at_the_call_and_back(tmp_path, monkeypatch):
    from PySide6.QtCore import QCoreApplication, QSettings

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import SourceConfig

    away, _ = _away()
    QCoreApplication.setApplicationName("PhoneAwayWindowTest")
    QSettings().clear()
    col = _collection()
    col.sources.append(SourceConfig(id="phone-1", name="Phone Cam", kind="browser",
                                    settings={"phone": "abc123", "url": "", "away": True}))
    w = MainWindow(col, tmp_path / "scenes.json")
    # an earlier test's window still has its own look 4 s after it was made; it has no such leaf, so in the middle
    # of this test it switched the phone off (CI 2026-12-22, and about every other run on a slow computer)
    sync = MainWindow._sync_phones_away
    monkeypatch.setattr(MainWindow, "_sync_phones_away", lambda self: sync(self) if self is w else False)
    try:
        assert w._sync_phones_away()  # (run 4 s after start, with the phone page server)
        assert "away" not in w.collection.source("phone-1").settings  # left from before SprigCast closed
        monkeypatch.setattr(phone_away, "_away", away)
        monkeypatch.setattr(w, "_away_wired", False, raising=False)
        w._sync_phones_away()
        assert away.is_home is not None
        away.turn_on("abc123")
        assert _until(lambda: _Socket.made)
        _Socket.made[-1].textMessageReceived.emit('{"type":"knock","name":"Pixel"}')
        assert w.collection.source("phone-1").settings.get("away") is True
        away.home("abc123")
        assert "away" not in w.collection.source("phone-1").settings
    finally:
        away.close()
        w.close()
        QSettings().clear()


def test_an_answer_for_a_watch_thats_gone_is_dropped():
    """Hemlock, 2026-12-25: Python crashed emitting Watch._made from the "phone-away-room" thread, the Watch freed
    meanwhile (a phone removed, SprigCast closing). The thread holds only a weak reference now: an answer for a
    Watch that's gone is dropped on the window's thread."""
    import gc
    import threading

    _qt()
    got = []

    class Owner(QObject):
        def answer(self, value):
            got.append(value)

    kept, gone = Owner(), Owner()
    to_kept, to_gone = phone_away._hand_back(kept, "answer"), phone_away._hand_back(gone, "answer")
    del gone
    gc.collect()
    threads = [threading.Thread(target=to_kept, args=("ready",)), threading.Thread(target=to_gone, args=("lost",))]
    for thread in threads:
        thread.start()
        thread.join()
    _until(lambda: got)
    assert got == ["ready"]
