"""The extension's link while live (user 2026-12-25 "lets fix it"): one sleeping WebSocket instead of a call every
few seconds. Posts go over it, picks are taken when the helper says they wait, an older helper keeps the calls."""

import json

import pytest

pytest.importorskip("PySide6.QtWebSockets")

from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtWidgets import QApplication

from sprigcast import extension_link as ext


@pytest.fixture(scope="module", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


class FakeSocket(QObject):
    connected = Signal()
    disconnected = Signal()
    textMessageReceived = Signal(str)

    def __init__(self):
        super().__init__()
        self.url = ""
        self.headers = {}
        self.sent: list[str] = []
        self.code = 1000

    def open(self, request):
        self.url = request.url().toString()
        names = [bytes(h.data()).decode() for h in request.rawHeaderList()]
        self.headers = {name: bytes(request.rawHeader(name).data()).decode() for name in names}

    def sendTextMessage(self, text):
        self.sent.append(text)

    def close(self):
        pass

    def closeCode(self):
        return self.code

    def say(self, data):
        self.textMessageReceived.emit(data if isinstance(data, str) else json.dumps(data))

    def drop(self, code):
        self.code = code
        self.disconnected.emit()


@pytest.fixture
def link(monkeypatch):
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", lambda job, *a, **k: job())
    calls = []
    monkeypatch.setattr(ext, "_post", lambda path, auth, body=None, method="POST", timeout=10.0:
                        calls.append((path, method)) or {"picks": [], "acts": []})
    made: list[FakeSocket] = []

    def factory():
        made.append(FakeSocket())
        return made[-1]

    one = ext.Link()
    one._auth = "42.secretkey"
    one._socket_factory = factory
    one.calls, one.made = calls, made
    yield one
    one.keep_link(False)


def up(link):
    link.keep_link(True)
    socket = link.made[-1]
    socket.connected.emit()
    socket.say({"type": "hello"})
    QCoreApplication.processEvents()
    return socket


def test_the_key_goes_in_the_header_never_the_url(link):
    link.keep_link(True)
    socket = link.made[-1]
    assert socket.url == "wss://extension.slothbloom.com/v1/link?channel=42"
    assert "secretkey" not in socket.url
    assert socket.headers["authorization"] == "Bearer 42.secretkey"
    socket.connected.emit()
    assert socket.sent == []
    assert not link.link_up
    socket.say({"type": "hello"})
    assert link.link_up


def test_posts_go_over_the_link_and_nothing_is_called(link):
    socket = up(link)
    link._busy.acquire()  # (as a round holds it)
    link._send("42.secretkey", lambda: [("/v1/snapshot", b'{"on":[]}', "POST"),
                                        ("/v1/points", {"viewers": {"1": [1, 2, 3]}}, "POST")])
    QCoreApplication.processEvents()
    sent = [json.loads(t) for t in socket.sent if t.startswith("{")]
    assert len(sent) == 1 and sent[0]["type"] == "posts"  # one message for the round
    posts = sent[0]["items"]
    assert [p["path"] for p in posts] == ["/v1/snapshot", "/v1/points"]
    assert posts[0]["body"] == '{"on":[]}'
    assert json.loads(posts[1]["body"]) == {"viewers": {"1": [1, 2, 3]}}
    assert link.calls == []
    link.tell({"7": "Your acorn flew!"})
    QCoreApplication.processEvents()
    assert json.loads(socket.sent[-1])["items"][0]["path"] == "/v1/told"
    assert link.calls == []


def test_a_round_with_a_reset_clean_up_goes_by_plain_calls(link):
    socket = up(link)
    ran = []
    link._busy.acquire()
    link._send("42.secretkey", lambda: [("/v1/journals", {"keepers": {"7": {}}}, "POST"),
                                        ("local:forgotten", lambda: ran.append(list(link.calls)), "CALL")])
    QCoreApplication.processEvents()
    assert ran == [[("/v1/journals", "POST")]]  # only after the helper took the post
    assert not [t for t in socket.sent if '"posts"' in t]


def test_picks_are_taken_only_when_the_helper_says_they_wait(link, monkeypatch):
    up(link)
    rounds = []
    monkeypatch.setattr(link, "_round", lambda auth, on, monthly, snap, picks, live: rounds.append(picks)
                        or link._busy.release())
    link._picks_at = 1000.0
    link.tick({"critter_catch"}, {}, now=1010.0)
    assert rounds == [True] or rounds == [False]  # (the snapshot round)
    rounds.clear()
    link._snapshot_at = 0
    link.tick({"critter_catch"}, {}, now=1015.0)
    assert rounds == [False]  # nothing waits: no picks call
    link.made[-1].say({"type": "waiting"})
    link.tick({"critter_catch"}, {}, now=1020.0)
    assert rounds[-1] is True
    link.tick({"critter_catch"}, {}, now=1025.0)
    assert rounds[-1] is False
    link.tick({"critter_catch"}, {}, now=1020.0 + ext.PICKS_FALLBACK_S)
    assert rounds[-1] is True  # every few minutes anyway


def test_without_the_link_the_calls_go_as_before(link, monkeypatch):
    rounds = []
    monkeypatch.setattr(link, "_round", lambda auth, on, monthly, snap, picks, live: rounds.append(picks)
                        or link._busy.release())
    link._picks_at = 1000.0
    link.tick({"critter_catch"}, {}, now=1000.0 + ext.ACTS_EVERY_S)
    assert rounds == [True]
    link._busy.acquire()
    link._send("42.secretkey", lambda: [("/v1/snapshot", b"{}", "POST")])
    assert link.calls == [("/v1/snapshot", "POST")]


def test_an_older_helper_without_the_link_keeps_the_calls(link):
    for _ in range(ext.LINK_TRIES):
        link.keep_link(True)
        link.made[-1].drop(1006)  # the upgrade answered 404: closed without a hello
        if link.link is not None:
            link.link._open()
    assert link.link is None
    link.keep_link(True)
    assert link.link is None  # the calls go as before for a while
    link._link_off_until = 0.0  # (LINK_RECHECK_S later)
    link.keep_link(True)
    assert link.link is not None


def test_unpaired_on_the_helper_clears_the_key(link):
    socket = up(link)
    socket.drop(4401)
    assert link.link_up is False
    assert link._auth == ""
    assert link.status.startswith("not connected")
    assert link.link is None


def test_a_dropped_link_tries_again_later_and_sends_everything_again(link):
    socket = up(link)
    link._last_snapshot = "something"
    socket.drop(1006)
    assert link.link_up is False
    assert link.link is not None and link.link._retry.isActive()
    link.link._open()
    again = link.made[-1]
    assert again is not socket
    again.connected.emit()
    again.say({"type": "hello"})
    assert link.link_up and link._last_snapshot == ""


def test_off_air_the_link_closes(link):
    up(link)
    link.keep_link(False)
    assert link.link is None and not link.link_up


def test_a_viewers_act_is_taken_and_played_right_away_not_at_the_next_tick(link, monkeypatch):
    """(user 2026-12-26: "the delay for throw anyway for it to be instant or faster") The helper's "waiting" asks
    for a look at once, and so do acts that a round brought back: neither waits for the 5 s timer."""
    looks = []
    link.look_now = lambda: looks.append(len(link.acts))
    link.keep_link(True)
    link.made[-1].connected.emit()
    link.made[-1].say({"type": "hello"})
    link.made[-1].say({"type": "waiting"})
    assert looks == []  # never inside the socket's own call
    QCoreApplication.processEvents()
    assert looks == [0] and link._waiting is True  # that look's tick takes the picks
    with link._acts_lock:
        link.acts.append({"user": "7", "kind": "throw"})
    link._soon()  # (what a round does once it has a viewer's acts)
    QCoreApplication.processEvents()
    assert looks == [0, 1]
    link.look_now = None
    link._soon()
    QCoreApplication.processEvents()
    assert looks == [0, 1]
