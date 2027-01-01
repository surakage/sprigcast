"""Control From Anywhere, the PC's link (app/anywhere_link.py): the room, the sealed hellos, the phone's session."""

import json
import os
from dataclasses import dataclass

import pytest
from PySide6.QtCore import QObject, Signal

from sprigcast.app import anywhere_link as al
from sprigcast.control import anywhere as aw
from sprigcast.control.protocol import auth_string


@dataclass
class Device:
    id: str
    name: str
    key: str


class FakeSocket(QObject):
    connected = Signal()
    disconnected = Signal()
    textMessageReceived = Signal(str)
    binaryMessageReceived = Signal(bytes)

    def __init__(self):
        super().__init__()
        self.texts, self.frames, self.opened = [], [], []

    def open(self, request):
        self.opened.append(bytes(request.rawHeader("Authorization")).decode())
        self.connected.emit()

    def sendTextMessage(self, text):
        self.texts.append(text)

    def sendBinaryMessage(self, data):
        self.frames.append(bytes(data))

    def close(self):
        self.disconnected.emit()

    def closeCode(self):
        return 1000


class FakeApi:
    later_ok = False
    caller = None
    actions: dict = {}

    def run(self, name, data):
        return {"ran": name}


class FakeServer:
    def __init__(self, device):
        self.pairing = type("P", (), {"devices": [device]})()
        self.adopted = []
        self.native = FakeApi()

    def adopt_anywhere(self, peer, device):
        session = al.make_session(self.native, None, device)
        self.adopted.append((peer, session))
        peer.textMessageReceived.connect(lambda text: [peer.sendTextMessage(out) for out in session.receive(text)
                                                       if isinstance(out, str)])
        peer.sendTextMessage(session.hello())


@pytest.fixture
def setup(qapp, monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings

    store: dict = {}

    class Settings:
        def value(self, k, d=None):
            return store.get(k, d)

        def setValue(self, k, v):
            store[k] = v

        def remove(self, k):
            store.pop(k, None)

        def sync(self):
            pass

    monkeypatch.setattr(al, "_settings", lambda: Settings())
    from sprigcast import anywhere_alerts, community

    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    anywhere_alerts.forget()
    calls = []
    monkeypatch.setattr(al, "_call", lambda method, path, token, body=None: calls.append((method, path)) or 201)

    class Now:
        def __init__(self, fn):
            self.fn = fn

    from sprigcast.core import workers

    class Done:
        def __init__(self, value):
            self.value = value

        def result(self):
            return self.value

        def exception(self):
            return None

        def add_done_callback(self, cb):
            cb(self)

    monkeypatch.setattr(workers, "run", lambda job, *a, name="": Done(job()))
    device = Device("d1", "Sura's Phone", "paired-key-123")
    server = FakeServer(device)
    sockets = []
    links = al.Links(server, socket_factory=lambda: sockets.append(FakeSocket()) or sockets[-1])
    return links, server, device, sockets, calls, store


def _phone_joins(links, server, device, socket):
    secret = al.load_secret(device.id)
    names = aw.names(secret)
    socket.textMessageReceived.emit(json.dumps({"t": "phones", "n": 1}))
    pc_hello = socket.frames[-1]
    pc_random = aw.open_hello(names.seal_key, aw.FROM_PC, pc_hello)
    assert pc_random is not None
    phone_random = os.urandom(16)
    socket.binaryMessageReceived.emit(aw.hello_frame(names.seal_key, aw.FROM_PHONE, phone_random))
    key = aw.session_key(names.seal_key, pc_random, phone_random)
    return key, aw.Opener(key, aw.FROM_PC)


def test_off_to_start_then_a_room_and_a_sealed_session(setup):
    links, server, device, sockets, calls, store = setup
    links.sync()
    assert not sockets and not calls  # every switch off: nothing reached
    links.set_on(device.id, True)
    assert calls == [("PUT", f"/v1/rooms/{aw.room(al.load_secret(device.id))}")]
    socket = sockets[0]
    assert socket.opened[0] == f"Bearer {aw.names(al.load_secret(device.id)).pc_token}"
    key, opener = _phone_joins(links, server, device, socket)
    assert server.adopted
    hello = json.loads(opener.open(socket.frames[-1]))["hello"]
    counter = 1
    auth = auth_string(device.key, hello["auth"]["salt"], hello["auth"]["challenge"])
    socket.binaryMessageReceived.emit(aw.seal(key, aw.FROM_PHONE, counter, json.dumps({"api": 0, "auth": auth})))
    assert "welcome" in json.loads(opener.open(socket.frames[-1]))
    for counter, (ask, code) in enumerate([({"do": "bloom.show", "bloom": "BRB"}, None),
                                           ({"do": "screenshot.take"}, "home_only"),
                                           ({"do": "stream.stop"}, "needs_hold"),
                                           ({"do": "stream.stop", "held": True}, None)], start=2):
        socket.binaryMessageReceived.emit(aw.seal(key, aw.FROM_PHONE, counter, json.dumps({"id": counter, **ask})))
        out = json.loads(opener.open(socket.frames[-1]))
        assert out["id"] == counter
        assert (out.get("error") or {}).get("code") == code


def test_a_wrong_key_is_refused(setup):
    links, server, device, sockets, calls, store = setup
    links.set_on(device.id, True)
    key, opener = _phone_joins(links, server, device, sockets[0])
    hello = json.loads(opener.open(sockets[0].frames[-1]))["hello"]
    bad = auth_string("not-the-key", hello["auth"]["salt"], hello["auth"]["challenge"])
    session = server.adopted[0][1]
    out = list(session.receive(json.dumps({"api": 0, "auth": bad})))
    assert getattr(out[0], "code", None) == 4009


def test_alerts_and_switching_off(setup):
    links, server, device, sockets, calls, store = setup
    links.set_on(device.id, True)
    secret = al.load_secret(device.id)
    links.alert("frames", {"what": "stream"})
    sent = json.loads(sockets[0].texts[-1])
    assert sent["t"] == "alert" and sent["kind"] == "frames"
    assert aw.open_alert(secret, sent["note"])["d"] == {"what": "stream"}
    assert {"t": "alerts", "pc_offline": True, "again_s": 300} in [json.loads(t) for t in sockets[0].texts]
    links.alert("made_up", {})
    assert json.loads(sockets[0].texts[-1])["kind"] == "frames"
    links.set_on(device.id, False)
    assert calls[-1][0] == "DELETE" and al.load_secret(device.id) is None and not links.links


def test_a_removed_phone_loses_its_link(setup):
    links, server, device, sockets, calls, store = setup
    links.set_on(device.id, True)
    server.pairing.devices = []
    links.sync()
    assert calls[-1][0] == "DELETE" and al.load_secret(device.id) is None
