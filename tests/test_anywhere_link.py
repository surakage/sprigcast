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


class Out:
    def __init__(self):
        self.sent = []

    def sendTextMessage(self, text):  # noqa: N802
        self.sent.append(json.loads(text))


def _chat_session(api, events=("chat",)):
    peer, qt = Out(), QObject()
    qt.sendTextMessage = peer.sendTextMessage
    session = al.make_session(FakeApi(), None, Device("d1", "Phone", "k"), qt)
    session.welcomed, session.api_version = True, api
    session._set_events(list(events))
    return session, peer.sent, qt


@pytest.mark.parametrize("api", [0, 1])
def test_chat_goes_out_in_batches_in_order(qapp, api):
    session, sent, _keep = _chat_session(api)
    line = {"platform": "kick", "id": "1", "user": "Fern", "userId": "9", "text": "hi"}
    assert session.event("chat.received", line) is None  # never one by one
    body = [m.get("data", m) for m in sent]
    assert len(sent) == 1 and sent[0]["event"] == "chat.batch"  # the first after a quiet spell goes at once
    assert body[0]["events"][0]["event"] == "chat.received" and body[0]["skipped"] == 0
    for n in range(2, 5):
        session.event("chat.received", {**line, "id": str(n)})
    session.event("chat.deleted", {"platform": "kick", "id": "3"})
    assert len(sent) == 1 and session.chat._timer.isActive()
    session.chat._timer.stop()
    session.chat.flush()
    got = sent[1].get("data", sent[1])["events"]
    assert [e["event"] for e in got] == ["chat.received"] * 3 + ["chat.deleted"]
    assert (got[0]["data"] if api else got[0])["userId"] == "9"  # each just as it comes at home


def test_a_flood_keeps_the_newest_lines_and_says_how_many_it_left_out(qapp):
    session, sent, _keep = _chat_session(1)
    for n in range(al.CHAT_MOST + 11):
        session.event("chat.received", {"platform": "twitch", "id": str(n)})
    session.event("chat.cleared", {"platform": "twitch", "userId": "5"})
    session.chat.flush()
    data = sent[1]["data"]
    assert data["skipped"] == 10 and len(data["events"]) == al.CHAT_MOST + 1
    assert data["events"][-2]["data"]["id"] == str(al.CHAT_MOST + 10)
    assert data["events"][-1]["event"] == "chat.cleared"


def test_other_events_go_at_once_and_sound_levels_stay_home(qapp):
    session, sent, _keep = _chat_session(1, ("chat", "bloom", "meters"))
    assert json.loads(session.event("bloom.shown", {"bloom": "BRB"}))["event"] == "bloom.shown" and not sent
    assert session.event("meters", {"levels": {}}) is None and session.unknown_events == ["meters"]
    only, sent, _keep2 = _chat_session(1, ("chat.received",))  # asked for by its own name
    assert only.event("chat.received", {"id": "1"}) is None and sent[0]["event"] == "chat.batch"


def test_a_phone_that_comes_back_without_the_count_going_up_still_gets_a_hello(setup):
    links, server, device, sockets, calls, store = setup
    links.set_on(device.id, True)
    socket = sockets[0]
    _phone_joins(links, server, device, socket)
    names = aw.names(al.load_secret(device.id))
    before = len(socket.frames)
    again = os.urandom(16)
    socket.binaryMessageReceived.emit(aw.hello_frame(names.seal_key, aw.FROM_PHONE, again))  # count stays at 1
    pc_hellos = [f for f in socket.frames[before:] if aw.open_hello(names.seal_key, aw.FROM_PC, f) is not None]
    assert len(pc_hellos) == 1
    pc_random = aw.open_hello(names.seal_key, aw.FROM_PC, pc_hellos[0])
    opener = aw.Opener(aw.session_key(names.seal_key, pc_random, again), aw.FROM_PC)
    assert "hello" in json.loads(opener.open(socket.frames[-1]))


def test_the_phone_asks_the_pc_to_turn_it_on(setup, monkeypatch):
    """phone.anywhere {"on": true} (the phone's setup page): waiting until Turn On on the PC, then on with its
    secret; Not Now answers declined, and asking again shows the question again."""
    from types import SimpleNamespace

    from sprigcast.control import native, who

    links, server, device, sockets, calls, store = setup
    got = {}
    monkeypatch.setattr(native, "register_action", lambda name, doc, args, run: got.setdefault(name, run))
    monkeypatch.setattr(who, "asker_home", lambda: True)
    monkeypatch.setattr(al, "_asks", {})
    al.register_actions(links)
    run = got["phone.anywhere"]
    shown = []
    host = SimpleNamespace(ask_anywhere_on=lambda name, answer: shown.append((name, answer)) or object())
    api = SimpleNamespace(caller=SimpleNamespace(key=device.key), host=host)
    assert run(api, {"on": True}) == {"on": False, "waiting": True}
    assert run(api, {"on": True}) == {"on": False, "waiting": True}
    assert len(shown) == 1  # one question, however often the phone asks
    shown[0][1](True)
    out = run(api, {"on": True})
    assert out["on"] is True and out["secret"] == al.secret_text(device.id)
    run(api, {"on": False})
    assert run(api, {"on": True})["waiting"]
    shown[1][1](False)
    with pytest.raises(native.ApiError) as no:
        run(api, {"on": True})
    assert no.value.code == "declined"
    assert run(api, {"on": True})["waiting"] and len(shown) == 3


def test_the_pc_cards_count_down(qapp):
    """Dew 01-01: Send Your Stream Keys? ran out unseen. Both phone questions show how long they stay."""
    from PySide6.QtWidgets import QLabel, QWidget

    from sprigcast.app import control_server

    host = control_server.WindowHost.__new__(control_server.WindowHost)
    host.w = QWidget()
    for ask in (host.ask_send_keys, host.ask_anywhere_on):
        card = ask("Pixel", lambda yes: None)
        lines = [label.text() for label in card.findChildren(QLabel)]
        assert "Closes by itself in 60 s" in lines
        card.reject()


def test_a_session_the_pc_lets_go_asks_the_phone_to_link_again(setup):
    """Dew 01-01 run C: the PC let the phone's session go while the room stayed up, and the phone talked to nobody.
    A new PC hello (new random) tells it to start over."""
    links, server, device, sockets, calls, store = setup
    links.set_on(device.id, True)
    socket = sockets[0]
    _phone_joins(links, server, device, socket)
    link = links.links[device.id]
    before = socket.frames[-1]
    peer = server.adopted[-1][0]
    peer.abort()  # the control server lets it go
    names = aw.names(al.load_secret(device.id))
    again = socket.frames[-1]
    assert again != before and aw.open_hello(names.seal_key, aw.FROM_PC, again) is not None
    assert link.peer is None
    _phone_joins(links, server, device, socket)
    sent = len(socket.frames)
    server.adopted[-1][0].abort()  # let go again at once (a refused sign-in): no second hello, so no loop
    assert len(socket.frames) == sent


def test_a_hello_before_the_rooms_count_links_once(setup):
    """Dew 01-01: each link from anywhere was adopted twice in 0.6 s. When the phone's hello came before the room's
    phone count, the count ended that session and sent a new random."""
    links, server, device, sockets, calls, store = setup
    links.set_on(device.id, True)
    socket = sockets[0]
    names = aw.names(al.load_secret(device.id))
    socket.binaryMessageReceived.emit(aw.hello_frame(names.seal_key, aw.FROM_PHONE, os.urandom(16)))
    assert len(server.adopted) == 1
    hello = socket.frames[-1]
    socket.textMessageReceived.emit(json.dumps({"t": "phones", "n": 1}))
    assert len(server.adopted) == 1 and not server.adopted[0][0].closed and socket.frames[-1] == hello
    assert links.links[device.id].phones == 1  # the PC's sealed hello to it went out (not dropped for no phone)
