"""The web-link door: /api/<action> on the control port."""

import json

import pytest

from test_control_api import FakeHost, _collection, _qt, _wait

from sprigcast.control import web
from sprigcast.control.native import NativeApi


def _request(text: str) -> web.Request:
    request = web.parse(text.encode())
    assert request is not None
    return request


def _api():
    host = FakeHost(_collection())
    return NativeApi(host), host


def test_parse_waits_for_the_whole_request():
    assert web.parse(b"GET /api HTTP/1.1\r\nHost: x\r\n") is None  # headers not done
    assert web.parse(b"POST /api/x HTTP/1.1\r\nContent-Length: 10\r\n\r\n{}") is None  # body not done
    request = _request("GET /api/bloom.show?bloom=BRB&shape=vertical HTTP/1.1\r\nHost: x\r\n\r\n")
    assert request.path == "/api/bloom.show" and request.query == {"bloom": "BRB", "shape": "vertical"}
    assert web.is_websocket(b"GET /sprigcast HTTP/1.1\r\nUpgrade: websocket\r\n\r\n")
    assert not web.is_websocket(b"GET /api HTTP/1.1\r\n\r\n")


def test_links_run_actions_with_the_password():
    api, host = _api()
    ok = dict(enabled=True, password="leafy")
    status, body = web.handle(api, _request("GET /api/bloom.show?bloom=BRB&password=leafy HTTP/1.1\r\n\r\n"), **ok)
    assert status == 200 and body["ok"] and host.collection.active_scenes["horizontal"] == "brb-h"
    # Query values become numbers and booleans; a JSON body works too.
    status, body = web.handle(api, _request(
        "GET /api/sound.volume?sound=Mic&db=-12 HTTP/1.1\r\nAuthorization: Bearer leafy\r\n\r\n"), **ok)
    assert status == 200 and body["result"]["volumeDb"] == -12.0
    raw = '{"sound": "Mic", "muted": true}'
    status, body = web.handle(api, _request(
        f"POST /api/sound.mute HTTP/1.1\r\nX-SprigCast-Password: leafy\r\nContent-Length: {len(raw)}\r\n\r\n{raw}"), **ok)
    assert status == 200 and host.collection.source("mic").settings["muted"] is True
    # /api alone lists the actions.
    status, body = web.handle(api, _request("GET /api?password=leafy HTTP/1.1\r\n\r\n"), **ok)
    assert any(a["do"] == "bloom.show" for a in body["result"]["actions"])
    # Errors carry a fitting status.
    assert web.handle(api, _request("GET /api/bloom.show?bloom=Nope&password=leafy HTTP/1.1\r\n\r\n"), **ok)[0] == 404
    assert web.handle(api, _request("GET /api/bloom.show?bloom=BRB&password=nope HTTP/1.1\r\n\r\n"), **ok)[0] == 401


def test_links_are_safe_by_default():
    api, host = _api()
    req = "GET /api/stream.start?password=leafy HTTP/1.1\r\n\r\n"
    assert web.handle(api, _request(req), enabled=False, password="leafy")[0] == 403  # off
    assert web.handle(api, _request(req), enabled=True, password="")[0] == 403  # no password set
    evil = "GET /api/stream.start?password=leafy HTTP/1.1\r\nOrigin: https://example.com\r\n\r\n"
    assert web.handle(api, _request(evil), enabled=True, password="leafy")[0] == 403
    assert host.live is None
    # The whole host counts: a site whose name only starts like this PC's is another site.
    for origin, status in (("http://localhost.example.com", 403), ("http://127.0.0.1.example.com", 403),
                           ("http://localhost:8080", 200), ("http://[::1]:8080", 200), ("null", 200)):
        req = f"GET /api/bloom.show?bloom=BRB&password=leafy HTTP/1.1\r\nOrigin: {origin}\r\n\r\n"
        assert web.handle(api, _request(req), enabled=True, password="leafy")[0] == status, origin


def test_localhost_by_its_ipv6_address_connects_too():
    """An app that connects to "localhost" tries ::1 first; with nobody there Windows waited about 2 s before
    trying 127.0.0.1 (2,020 ms on the PC, 2026-11-21)."""
    app = _qt()
    from PySide6.QtCore import QUrl
    from PySide6.QtNetwork import QHostAddress, QTcpServer
    from PySide6.QtWebSockets import QWebSocket

    from sprigcast.app.control_server import ControlServer
    from sprigcast.control.api import ControlApi

    probe = QTcpServer()
    if not probe.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHostIPv6), 0):
        pytest.skip("this machine has no ::1")
    probe.close()
    host = FakeHost(_collection())
    server = ControlServer(ControlApi(host), native=NativeApi(host))
    assert server.start(0, password="")
    ws, got = QWebSocket(), []
    ws.textMessageReceived.connect(lambda t: got.append(json.loads(t)))
    try:
        assert server.tcp6 is not None and server.tcp6.serverPort() == server.port
        ws.open(QUrl(f"ws://[::1]:{server.port}/sprigcast"))
        assert _wait(app, lambda: got and "hello" in got[0])
    finally:
        ws.close()
        server.stop()
    assert server.tcp6 is None
    # Open to the network: one listener on every address, as before.
    assert server.start(0, password="leafy", lan=True)
    try:
        assert server.tcp6 is None
    finally:
        server.stop()


def test_one_port_serves_links_and_websockets():
    app = _qt()
    from PySide6.QtCore import QUrl
    from PySide6.QtNetwork import QTcpSocket
    from PySide6.QtWebSockets import QWebSocket

    from sprigcast.app.control_server import ControlServer
    from sprigcast.control.api import ControlApi

    host = FakeHost(_collection())
    server = ControlServer(ControlApi(host), native=NativeApi(host))
    server.web_door = True
    assert server.start(0, password="leafy")
    ws, got = QWebSocket(), []
    ws.textMessageReceived.connect(lambda t: got.append(json.loads(t)))
    sock, reply = QTcpSocket(), bytearray()
    sock.readyRead.connect(lambda: reply.extend(bytes(sock.readAll())))
    try:
        ws.open(QUrl(f"ws://127.0.0.1:{server.port}/sprigcast"))
        assert _wait(app, lambda: got and "hello" in got[0])
        sock.connectToHost("127.0.0.1", server.port)
        assert _wait(app, lambda: sock.state() == QTcpSocket.SocketState.ConnectedState)
        sock.write(b"GET /api/bloom.show?bloom=BRB HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer leafy\r\n\r\n")
        assert _wait(app, lambda: b"\r\n\r\n" in reply and reply.endswith(b"}"))
        head, _, body = bytes(reply).partition(b"\r\n\r\n")
        assert head.startswith(b"HTTP/1.1 200") and json.loads(body)["ok"] is True
        assert host.collection.active_scenes["horizontal"] == "brb-h"
        # The WebSocket app keeps working on the same port.
        ws.sendTextMessage(json.dumps({"auth": "x"}))  # wrong password: closed
        assert _wait(app, lambda: ws.state().name == "UnconnectedState" or len(server.sessions) == 0)
    finally:
        ws.close()
        sock.close()
        server.stop()


def test_api_bloom_families_in_one_pass_match_linked_with():
    """The API's look at what changed asked linked_with scene by scene (409 ms on the PC with a big garden)."""
    import random
    from types import SimpleNamespace

    from sprigcast.control.native import NativeApi
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    rng = random.Random(7)
    for _ in range(200):
        shapes = ["horizontal", "vertical", "third"][:rng.randint(1, 3)]
        n = rng.randint(1, 20)
        scenes = [Scene(id=f"s{i}", name=f"S{i}", canvas=rng.choice(shapes), kind=rng.choice(["show", "show", "part"]))
                  for i in range(n)]
        for s in scenes:
            if rng.random() < 0.5:
                s.linked_to = f"s{rng.randrange(n)}"
        col = SceneCollection(canvases=[Canvas(id=c, width=10, height=10) for c in shapes], scenes=scenes)
        api = NativeApi.__new__(NativeApi)
        api.host = SimpleNamespace(collection=col)
        families = api._families()
        for s in scenes:
            assert [x.id for x in families[s.id]] == [x.id for x in col.linked_with(s.id)]


def test_connections_that_closed_are_let_go(monkeypatch):
    """Every app that connected left its sockets behind for good (the 24/7's helper connects all day long)."""
    import gc
    import socket

    app = _qt()
    from PySide6.QtCore import QUrl
    from PySide6.QtNetwork import QTcpSocket
    from PySide6.QtWebSockets import QWebSocket
    from shiboken6 import createdByPython

    from sprigcast.app import control_server
    from sprigcast.app.control_server import ControlServer
    from sprigcast.control.api import ControlApi

    monkeypatch.setattr(control_server, "WEB_TIMEOUT_MS", 500)  # (its timer holds the socket until then)

    def kept() -> int:  # (the server's ends: the ones Qt made)
        gc.collect()
        return sum(type(o) in (QTcpSocket, QWebSocket) and not createdByPython(o) for o in gc.get_objects())

    server = ControlServer(ControlApi(FakeHost(_collection())), native=NativeApi(FakeHost(_collection())))
    server.web_door = True
    assert server.start(0, password="leafy")
    before = kept()
    try:
        for _ in range(6):
            ws, got = QWebSocket(), []
            ws.textMessageReceived.connect(got.append)
            ws.open(QUrl(f"ws://127.0.0.1:{server.port}/sprigcast"))
            assert _wait(app, lambda: got and server.sessions)
            ws.close()
            assert _wait(app, lambda: not server.sessions)
            ws.deleteLater()
            with socket.create_connection(("127.0.0.1", server.port)) as link:
                link.sendall(b"GET /api HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer leafy\r\n\r\n")
                link.settimeout(0.01)
                reply = bytearray()

                def answered() -> bool:
                    try:
                        reply.extend(link.recv(65536))
                    except TimeoutError:
                        pass
                    return b"\r\n\r\n" in reply

                assert _wait(app, answered)
        del ws
        assert _wait(app, lambda: kept() <= before + 1), f"{kept() - before} kept"
    finally:
        server.stop()
