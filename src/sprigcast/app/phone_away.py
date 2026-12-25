"""Camera From Anywhere: a paired phone's camera reaches SprigCast off home Wi-Fi, through the guest link.

(User 2026-12-20, Briar's thread: "lets use guest link to send the camera".) Each Phone Camera leaf can have the
switch on. The phone turns it on over the home link (phone.away {code, on: true}, home network only) and gets a
32-byte secret. Both sides make the same names from it, so nothing else is exchanged and the same room comes back
after a restart:

    room     = first 16 letters of b64u(HMAC-SHA256(secret, "room"))
    host key = b64u(HMAC(secret, "host"))     SprigCast's key for the room (never leaves this PC but to the Worker)
    pass     = b64u(HMAC(secret, "pass"))     the phone's pass; the Worker keeps only its SHA-256

SprigCast makes (or renews) the room (POST /v1/phone-rooms) and keeps one small watch socket on it while the
switch is on (the room sleeps between messages; a "ping" every PING_S keeps home routers from dropping it). The
phone, away from home, joins the room as its guest with its pass; the watch hears "knock", and the same Phone leaf
shows the guest link's host page instead of its local page until the call is over or the phone is home again.

The secret is kept encrypted with the Control API's secrets (secret_store), never in the garden or a log. Logs name
a room by guest.short(room) only. There is no TURN relay (it costs money): a network that blocks direct calls
can't connect, as for any guest link.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import random
import threading
import time
import urllib.error
import urllib.request
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, QTimer, QUrl, Signal

from sprigcast.app import guest

log = logging.getLogger(__name__)

SECRET_BYTES = 32
SETTINGS_KEY = "phone_away/"  # + the leaf's code: the secret, encrypted (secret_store)
LEAF_KEY = "away"  # leaf setting: True while the leaf shows the guest link's host page (no secret in it)
FIRST_WAIT_S = 2.0
MOST_WAIT_S = 300.0
PING_S = 50
CHECK_S = 15  # how often a call in use is read (one tiny request), to put the leaf back when it ends
GONE_READS = 2  # the phone off the room this many reads in a row: the call is over

OFF, CONNECTING, WATCHING, IN_USE = "off", "connecting", "watching", "in use"
NO_INTERNET, TAKEN_OVER, PAIR_AGAIN = "no internet", "taken over", "pair again"
STATES = (OFF, CONNECTING, WATCHING, IN_USE, NO_INTERNET, TAKEN_OVER, PAIR_AGAIN)


def state_words(state: str) -> str:
    """The switch's state for people ("" when it's off)."""
    from sprigcast.core.lang import tr

    return {CONNECTING: tr("getting ready"), WATCHING: tr("ready"), IN_USE: tr("sending from away"),
            NO_INTERNET: tr("no internet here, trying again"),
            TAKEN_OVER: tr("another SprigCast is using it"),
            PAIR_AGAIN: tr("switch it off and on again")}.get(state, "")


def b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def from_b64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass(frozen=True)
class Names:
    room: str
    host_key: str
    pass_: str

    @property
    def pass_hash(self) -> str:
        return hashlib.sha256(self.pass_.encode("ascii")).hexdigest()

    def host_url(self, server: str = guest.SERVER) -> str:
        return f"{server}/h#{self.room}.{self.host_key}"


def names(secret: bytes) -> Names:
    def mac(word: str) -> str:
        return b64u(hmac.new(secret, word.encode("ascii"), hashlib.sha256).digest())

    return Names(room=mac("room")[:16], host_key=mac("host"), pass_=mac("pass"))


# The secret, kept with the Control API's secrets --------------------------------------------------------------

def _settings():
    from PySide6.QtCore import QSettings

    q = QSettings()
    q.setFallbacksEnabled(False)
    return q


def load_secret(code: str) -> bytes | None:
    from sprigcast.control import secret_store

    text = secret_store.unprotect(str(_settings().value(SETTINGS_KEY + code, "") or ""))
    try:
        secret = from_b64u(text) if text else b""
    except ValueError:
        secret = b""
    return secret if len(secret) == SECRET_BYTES else None


def save_secret(code: str, secret: bytes) -> None:
    from sprigcast.control import secret_store

    q = _settings()
    q.setValue(SETTINGS_KEY + code, secret_store.protect(b64u(secret)))
    q.sync()


def forget_secret(code: str) -> None:
    q = _settings()
    q.remove(SETTINGS_KEY + code)
    q.sync()


def saved_codes() -> list[str]:
    q = _settings()
    q.beginGroup(SETTINGS_KEY.rstrip("/"))
    try:
        return list(q.childKeys())
    finally:
        q.endGroup()


# The Worker ---------------------------------------------------------------------------------------------------

Opener = Callable[..., Any]


def _call(method: str, path: str, body: dict | None, key: str, opener: Opener, server: str) -> tuple[int, dict]:
    from sprigcast import __version__

    headers = {"User-Agent": f"SprigCast/{__version__}", "Accept": "application/json"}
    if key:
        headers["x-host-key"] = key
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(f"{server}{path}", method=method, headers=headers, data=data)
    try:
        with opener(request, timeout=guest.TIMEOUT_S) as reply:
            return int(getattr(reply, "status", 200)), json.loads(reply.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return int(exc.code), json.loads(exc.read() or b"{}")
        except ValueError:
            return int(exc.code), {}


def make_room(n: Names, opener: Opener = urllib.request.urlopen, server: str = guest.SERVER) -> str:
    """Make or renew the phone's room. The state to show: WATCHING's way on (CONNECTING), PAIR_AGAIN when another
    key holds the room, NO_INTERNET when the Worker can't be reached or answers wrongly."""
    try:
        status, body = _call("POST", "/v1/phone-rooms", {"id": n.room, "hostKey": n.host_key,
                                                         "passHash": n.pass_hash}, "", opener, server)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.info("camera from anywhere %s: room not reached (%s)", guest.short(n.room), type(exc).__name__)
        return NO_INTERNET
    if status == 409:
        log.warning("camera from anywhere %s: the room belongs to another key: pair the phone again",
                    guest.short(n.room))
        return PAIR_AGAIN
    if status != 200 or body.get("room") != n.room:
        log.warning("camera from anywhere %s: room service said %s %s", guest.short(n.room), status,
                    str(body.get("error", ""))[:40])
        return NO_INTERNET
    log.info("camera from anywhere %s: room %s", guest.short(n.room), "renewed" if body.get("renewed") else "made")
    return CONNECTING


def end_room(n: Names, opener: Opener = urllib.request.urlopen, server: str = guest.SERVER) -> bool:
    try:
        status, _ = _call("DELETE", f"/v1/rooms/{n.room}", None, n.host_key, opener, server)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        log.info("camera from anywhere %s: room not ended (%s)", guest.short(n.room), type(exc).__name__)
        return False
    log.info("camera from anywhere %s: room ended (%s)", guest.short(n.room), status)
    return status in (200, 404)


def _socket_url(room: str, server: str) -> str:
    return server.replace("https://", "wss://", 1).replace("http://", "ws://", 1) + f"/v1/room/{room}?role=watch"


class _Pipe(QObject):
    """Brings a side thread's answer to the window's thread. One for the module, never deleted: a thread that emits
    on a Watch or Away freed meanwhile (a phone removed, SprigCast closing) crashed Python (Hemlock, test run
    2026-12-25: segfault emitting Watch._made from "phone-away-room"). The thread holds only a weak reference."""

    got = Signal(object, object, object)  # weak reference to the owner, the method's name, the answer


def _deliver(ref, name: str, value) -> None:
    owner = ref()
    if owner is not None:
        getattr(owner, name)(value)


_pipe: _Pipe | None = None


def _hand_back(owner: QObject, name: str) -> Callable[[Any], None]:
    """A function a side thread calls with its answer: `owner.name(answer)` runs on the window's thread, unless the
    owner is gone by then."""
    global _pipe
    if _pipe is None:
        _pipe = _Pipe()
        _pipe.got.connect(_deliver)
    pipe, ref = _pipe, weakref.ref(owner)
    return lambda value: pipe.got.emit(ref, name, value)


class Watch(QObject):
    """One phone's watch on its room: made or renewed, then one socket that hears the phone knock."""

    knocked = Signal(str, str)  # code, the phone's name
    changed = Signal(str)  # code

    def __init__(self, code: str, secret: bytes, opener: Opener | None = None, server: str = guest.SERVER,
                 socket_factory: Callable[[], Any] | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.code = code
        self.n = names(secret)
        self.server = server
        self.opener = opener or urllib.request.urlopen
        self._factory = socket_factory
        self.state = CONNECTING
        self.socket = None
        self._wait = FIRST_WAIT_S
        self._up_at = 0.0  # when the room last said hello (the wait starts over only once a socket stays up)
        self._pong_at = 0.0  # the room's last answer to a ping (none for two pings: the socket is dead)
        self._wanted = True
        self._retry = QTimer(self, singleShot=True)
        self._retry.timeout.connect(self._begin)
        self._ping = QTimer(self, interval=PING_S * 1000)
        self._ping.timeout.connect(self._send_ping)

    def start(self) -> None:
        self._wanted = True
        self._begin()

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.changed.emit(self.code)

    def _begin(self) -> None:
        if not self._wanted:
            return
        if self.state in (OFF, TAKEN_OVER, PAIR_AGAIN):
            self._set(CONNECTING)  # (no internet stays said until the room answers)
        n, opener, server, answer = self.n, self.opener, self.server, _hand_back(self, "_room_ready")
        threading.Thread(target=lambda: answer(make_room(n, opener, server)), name="phone-away-room",
                         daemon=True).start()

    def _room_ready(self, state: str) -> None:
        if not self._wanted:
            return
        if state == PAIR_AGAIN:
            self._stop_socket()
            self._set(PAIR_AGAIN)
        elif state == NO_INTERNET:
            self._set(NO_INTERNET)
            self._again()
        else:
            self._open()

    def _open(self) -> None:
        self._stop_socket()
        if self._factory is not None:
            socket = self._factory()
        else:
            from PySide6.QtWebSockets import QWebSocket

            socket = QWebSocket()
        self.socket = socket
        socket.connected.connect(lambda s=socket: self._connected(s))
        socket.disconnected.connect(lambda s=socket: self._closed(s))
        socket.textMessageReceived.connect(lambda text, s=socket: self._text(s, text))
        socket.open(QUrl(_socket_url(self.n.room, self.server)))

    def _connected(self, socket) -> None:
        if socket is self.socket:
            socket.sendTextMessage(json.dumps({"type": "key", "key": self.n.host_key}))  # first: never in the URL
            self._pong_at = time.monotonic()
            self._ping.start()

    def _text(self, socket, text: str) -> None:
        if socket is not self.socket:
            return
        self._pong_at = time.monotonic()  # any word from the room: it's alive
        if text == "pong":
            return
        try:
            message = json.loads(text)
        except ValueError:
            return
        kind = message.get("type") if isinstance(message, dict) else None
        if kind == "hello":
            self._up_at = time.monotonic()
            if self.state != IN_USE:
                self._set(WATCHING)
            log.info("camera from anywhere %s: watching", guest.short(self.n.room))
        elif kind == "knock":
            name = str(message.get("name", "") or "")[:40]
            log.info("camera from anywhere %s: the phone is in", guest.short(self.n.room))
            self.knocked.emit(self.code, name)

    def _closed(self, socket) -> None:
        if socket is not self.socket:
            return  # one we already let go
        raw = socket.closeCode() if hasattr(socket, "closeCode") else 0
        code = int(getattr(raw, "value", raw) or 0)  # an enum, which int() refuses: it left the watch dead for good
        # a socket that stayed up a while starts the wait over; one cut soon after hello (some networks drop idle
        # sockets fast) keeps doubling it, so it doesn't make the room again every 2 s all day
        if self._up_at and time.monotonic() - self._up_at >= 2 * PING_S:
            self._wait = FIRST_WAIT_S
        self._up_at = 0.0
        self._stop_socket()
        if not self._wanted:
            return
        if code == 4409:
            log.warning("camera from anywhere %s: another SprigCast with this phone's key took over",
                        guest.short(self.n.room))
            self._set(TAKEN_OVER)
        elif code in (4403, 4404):
            log.warning("camera from anywhere %s: the room refused this SprigCast (%d): pair the phone again",
                        guest.short(self.n.room), code)
            self._set(PAIR_AGAIN)
        else:
            if self.state != IN_USE:
                self._set(NO_INTERNET if self.state != WATCHING else CONNECTING)
            self._again()

    def _again(self) -> None:
        wait = self._wait * random.uniform(0.8, 1.2)
        self._wait = min(self._wait * 2, MOST_WAIT_S)
        self._retry.start(int(wait * 1000))

    def _send_ping(self) -> None:
        socket = self.socket
        if socket is None:
            return
        if self._pong_at and time.monotonic() - self._pong_at > 2 * PING_S + 5:
            # no answer for two pings (after sleep or a network change a socket can look open for minutes):
            # let it go and connect again, so a knock isn't missed
            log.info("camera from anywhere %s: no answer from the room, connecting again", guest.short(self.n.room))
            self._closed(socket)
            return
        socket.sendTextMessage("ping")

    def _stop_socket(self) -> None:
        self._ping.stop()
        socket, self.socket = self.socket, None
        if socket is not None:
            for signal in (socket.connected, socket.disconnected, socket.textMessageReceived):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
            socket.close()
            if hasattr(socket, "deleteLater"):
                socket.deleteLater()

    def stop(self) -> None:
        self._wanted = False
        self._retry.stop()
        self._stop_socket()
        self._set(OFF)

    def use(self, on: bool) -> None:
        """The leaf shows the host page (on) or its own page again."""
        if on:
            self._set(IN_USE)
        elif self.state == IN_USE:
            self._set(WATCHING if self.socket is not None else CONNECTING)


class Away(QObject):
    """Every phone's switch: watches, the leaves that show a call, and phone.away's answers."""

    leaf_changed = Signal(str)  # code: the leaf's "away" setting changed (the window saves and refreshes)
    state_changed = Signal(str)

    def __init__(self, opener: Opener | None = None, server: str = guest.SERVER, socket_factory=None,
                 store: dict[str, bytes] | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.opener = opener or urllib.request.urlopen
        self.server = server
        self._factory = socket_factory
        self._store = store  # tests: secrets kept here instead of the settings
        self.watches: dict[str, Watch] = {}
        self.in_use: dict[str, int] = {}  # code -> reads in a row with the phone off the room
        self._check = QTimer(self, interval=CHECK_S * 1000)
        self._check.timeout.connect(self._read_calls)
        self._reading = False
        self.is_home: Callable[[str], bool] | None = None  # the phone is on its home link (the window sets it)

    # secrets (the settings, or a dict in tests)
    def _load(self, code: str) -> bytes | None:
        if self._store is not None:
            return self._store.get(code)
        return load_secret(code)

    def _save(self, code: str, secret: bytes) -> None:
        if self._store is not None:
            self._store[code] = secret
        else:
            save_secret(code, secret)

    def _forget(self, code: str) -> None:
        if self._store is not None:
            self._store.pop(code, None)
        else:
            forget_secret(code)

    def _codes(self) -> list[str]:
        return list(self._store) if self._store is not None else saved_codes()

    def sync(self, codes) -> None:
        """Watch each leaf of this garden whose switch is on. A leaf not here (another garden, or deleted and maybe
        undone) is only not watched: its switch stays on, so the phone's room isn't ended. Only phone.away off, or
        forgetting the phone, ends it."""
        codes = set(codes)
        for code in self._codes():
            if code in codes and code not in self.watches:
                secret = self._load(code)
                if secret is not None:
                    self._watch(code, secret)
        for code in list(self.watches):
            if code not in codes:
                self._unwatch(code)

    def _unwatch(self, code: str) -> None:
        watch = self.watches.pop(code, None)
        if watch is not None:
            watch.stop()
            watch.deleteLater()
        self._leave(code)

    def _watch(self, code: str, secret: bytes) -> Watch:
        watch = Watch(code, secret, self.opener, self.server, self._factory, parent=self)
        watch.knocked.connect(self._knocked)
        watch.changed.connect(self.state_changed.emit)
        self.watches[code] = watch
        watch.start()
        return watch

    def turn_on(self, code: str) -> dict[str, Any]:
        """phone.away on: the secret (the same one when the switch is already on) and the room."""
        secret = self._load(code)
        if secret is None:
            from sprigcast.core import privacy

            secret = os.urandom(SECRET_BYTES)
            self._save(code, secret)
            privacy.remember_secret(b64u(secret))
            log.info("camera from anywhere %s: switched on", guest.short(names(secret).room))
        watch = self.watches.get(code)
        if watch is None:
            watch = self._watch(code, secret)
        elif watch.state in (TAKEN_OVER, PAIR_AGAIN, NO_INTERNET):
            watch.start()  # the phone asked again: try again now
        return {"on": True, "secret": b64u(secret), "room": watch.n.room}

    def turn_off(self, code: str) -> None:
        watch = self.watches.pop(code, None)
        secret = self._load(code)
        n = watch.n if watch is not None else names(secret) if secret is not None else None
        if watch is not None:
            watch.stop()
            watch.deleteLater()
        self._forget(code)
        self._leave(code)
        if n is not None:
            log.info("camera from anywhere %s: switched off", guest.short(n.room))
            opener, server = self.opener, self.server
            threading.Thread(target=lambda: end_room(n, opener, server), name="phone-away-end", daemon=True).start()
        self.state_changed.emit(code)

    def state(self, code: str) -> dict[str, Any]:
        watch = self.watches.get(code)
        if watch is None:
            return {"on": False, "room": "", "state": OFF}
        return {"on": True, "room": watch.n.room, "state": watch.state}

    def host_url(self, code: str) -> str:
        """The page the leaf shows while the call is on ("" when it isn't)."""
        watch = self.watches.get(code)
        return watch.n.host_url(self.server) if watch is not None and code in self.in_use else ""

    def _knocked(self, code: str, name: str) -> None:
        if code in self.in_use or code not in self.watches:
            return
        self.in_use[code] = 0
        self.watches[code].use(True)
        self.leaf_changed.emit(code)
        if not self._check.isActive():
            self._check.start()

    def home(self, code: str) -> None:
        """The phone is on the home link again: the leaf shows its own page."""
        if code in self.in_use:
            log.info("camera from anywhere %s: the phone is home", guest.short(self.watches[code].n.room)
                     if code in self.watches else "")
            self._leave(code)

    def _leave(self, code: str) -> None:
        if self.in_use.pop(code, None) is None:
            return
        watch = self.watches.get(code)
        if watch is not None:
            watch.use(False)
        if not self.in_use:
            self._check.stop()
        self.leaf_changed.emit(code)

    def _read_calls(self) -> None:
        for code in list(self.in_use):
            if self.is_home is not None and self.is_home(code):
                self.home(code)
        if self._reading or not self.in_use:
            return
        self._reading = True
        rooms = {code: self.watches[code].n for code in self.in_use if code in self.watches}
        opener, server = self.opener, self.server
        answer = _hand_back(self, "_calls_read") if self.opener is urllib.request.urlopen else self._calls_read

        def read() -> None:
            out = {}
            try:
                for code, n in rooms.items():
                    session = guest.Session(room=n.room, key=n.host_key, guest_url="", host_url="")
                    try:
                        out[code] = guest.state(session, opener=opener, server=server)
                    except Exception as exc:  # noqa: BLE001 (a bad reply from a proxy: read as no answer)
                        log.info("camera from anywhere %s: status not read (%s)", guest.short(n.room),
                                 type(exc).__name__)
                        out[code] = {"status": 0}
            finally:  # always: else _reading stays on and the leaf never goes back to its own page
                answer(out)

        if self.opener is urllib.request.urlopen:
            threading.Thread(target=read, name="phone-away-read", daemon=True).start()
        else:
            read()  # tests: at once

    def _calls_read(self, out: dict[str, dict]) -> None:
        self._reading = False
        for code, read in out.items():
            if code not in self.in_use:
                continue
            if read.get("state") in ("ended", "off"):
                self._leave(code)
            elif read.get("status") == 200 and not read.get("here"):
                self.in_use[code] += 1
                if self.in_use[code] >= GONE_READS:
                    log.info("camera from anywhere %s: the call is over", guest.short(self.watches[code].n.room))
                    self._leave(code)
            elif read.get("status") == 200:
                self.in_use[code] = 0

    def close(self) -> None:
        for watch in self.watches.values():
            watch.stop()
        self._check.stop()


_away: Away | None = None

# Told once when away() first makes it (the window wires its leaf and state signals then: before, a first switch-on
# with no saved switches stayed unwired until the next edit, and a knock didn't switch the leaf).
on_made: Callable[[Away], None] | None = None


def away() -> Away:
    global _away
    if _away is None:
        _away = Away()
        if on_made is not None:
            on_made(_away)
    return _away


def forget_phone(code: str) -> None:
    """The phone was forgotten (its pairing removed): Camera From Anywhere for its leaf goes too, room and all."""
    if _away is not None or load_secret(code) is not None:
        away().turn_off(code)


def leaf_url(settings: dict[str, Any]) -> str:
    """The page a Phone leaf opens: its host page while a call from anywhere is on, else its own (settings url)."""
    if settings.get(LEAF_KEY) and _away is not None:
        url = _away.host_url(str(settings.get("phone", "")))
        if url:
            return url
    return str(settings.get("url", "") or "")
