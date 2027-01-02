"""Control From Anywhere, the PC's side: one outgoing link to away.slothbloom.com per phone with the switch on.

(User 2027-01-01, Honeysuckle's thread; relay = integrations/away-link, Cypress.) Nothing on the router changes: the
PC connects out, like the phone. The room only forwards sealed frames (control/anywhere.py), so it never reads what
passes. The switch lives in Tools > Phone & Guests > Your Phones, one per paired phone, off to start.

    switch on    a 32-byte secret for that phone (kept with the Control API's secrets), PUT the room, open /pc
    phone joins  {"t":"phones","n"} goes up: hellos both ways, then the phone signs in with its paired key inside
                 the sealed stream, as at home, and gets a session like any app (AnywhereSession: the allow-list)
    no phones    nothing is sent but the 30 s ping (the room sleeps)
    switch off   DELETE the room, forget the secret (a new one next time); removing the phone does the same
    idle         12 hours with no frame from the phone: the switch turns itself off

The phone gets the secret on the home link (phone.anywhere, home network only) or inside the Sign In a Phone QR.
Logs name a phone by its paired name and never print the secret, tokens, the room or what was sent.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import random
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QTimer, QUrl, Signal

from sprigcast.control import anywhere

log = logging.getLogger(__name__)

SERVER = os.environ.get("SPRIGCAST_AWAY_SERVER", "https://away.slothbloom.com")
ON_KEY = "anywhere_on/"  # + the paired device's id: True while its switch is on (no secret in it)
SECRET_KEY = "anywhere/"  # + the device's id: the secret, encrypted (secret_store)
USED_KEY = "anywhere_used/"  # + the device's id: when the phone last sent a frame (epoch seconds)
PING_S = 30
FIRST_WAIT_S, MOST_WAIT_S = 2.0, 300.0
IDLE_OFF_S = 12 * 3600
ALERT_KINDS = ("frames", "platform", "mic_away", "ends_soon", "recording", "needs")


def _settings():
    from PySide6.QtCore import QSettings

    q = QSettings()
    q.setFallbacksEnabled(False)
    return q


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def load_secret(device_id: str) -> bytes | None:
    from sprigcast.control import secret_store

    text = secret_store.unprotect(str(_settings().value(SECRET_KEY + device_id, "") or ""))
    try:
        raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)) if text else b""
    except ValueError:
        raw = b""
    return raw if len(raw) == anywhere.KEY_BYTES else None


def is_on(device_id: str) -> bool:
    return str(_settings().value(ON_KEY + device_id, "false")).lower() == "true" and load_secret(device_id) is not None


def secret_text(device_id: str) -> str | None:
    """The secret as the phone gets it (base64url), only while the switch is on."""
    secret = load_secret(device_id) if is_on(device_id) else None
    return _b64u(secret) if secret else None


def _set(device_id: str, on: bool) -> bytes | None:
    from sprigcast.control import secret_store

    q = _settings()
    if on:
        secret = load_secret(device_id) or os.urandom(anywhere.KEY_BYTES)
        q.setValue(SECRET_KEY + device_id, secret_store.protect(_b64u(secret)))
        q.setValue(ON_KEY + device_id, True)
        q.setValue(USED_KEY + device_id, int(time.time()))
    else:
        secret = load_secret(device_id)
        q.remove(SECRET_KEY + device_id)
        q.remove(ON_KEY + device_id)
        q.remove(USED_KEY + device_id)
    q.sync()
    return secret


def _call(method: str, path: str, token: str, body: dict | None = None) -> int:
    """One call to the relay, on a worker; its HTTP status (0 when it couldn't be reached)."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(SERVER + path, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json", "User-Agent": "SprigCast"})
    try:
        with urllib.request.urlopen(request, timeout=15) as answer:
            return answer.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (OSError, ValueError):
        return 0


class _Address:
    def toString(self) -> str:  # noqa: N802 - Qt's name: the control server asks every socket this
        return ""  # never the home network: asker_home() is False, so home-only actions refuse

    def isLoopback(self) -> bool:  # noqa: N802
        return False


class Peer(QObject):
    """Stands in for a QWebSocket in the control server: texts in from the phone, texts out sealed to it."""

    textMessageReceived = Signal(str)  # noqa: N815 - QWebSocket's names
    binaryMessageReceived = Signal(bytes)  # noqa: N815
    pong = Signal(int, bytes)
    disconnected = Signal()

    def __init__(self, link: Link):
        super().__init__()
        self.link = link
        self.closed = False
        self._code = 0

    def sendTextMessage(self, text: str) -> None:  # noqa: N802
        if not self.closed:
            self.link.send_text(text)

    def close(self, code=None, reason: str = "") -> None:
        if self.closed:
            return
        self.closed = True
        self._code = int(getattr(code, "value", code) or 1000)
        self.link.peer_closed(self)
        self.disconnected.emit()

    def closeCode(self):  # noqa: N802
        return self._code

    def peerAddress(self):  # noqa: N802
        return _Address()

    def peerPort(self) -> int:  # noqa: N802
        return 0

    def requestUrl(self):  # noqa: N802
        from sprigcast.app.control_server import NATIVE_PATH

        return QUrl(NATIVE_PATH)

    def ping(self, *_):
        self.pong.emit(0, b"")  # the room checks the link itself (the PC pings it every 30 s)

    def abort(self) -> None:
        self.close(1001)


class Link(QObject):
    """One phone's link to its room (UI thread)."""

    _called = Signal(str, int)

    def __init__(self, device, secret: bytes, adopt: Callable[[Peer, Any], None], socket_factory=None):
        super().__init__()
        self.device = device
        self.secret = secret
        # Logs name a phone by a short number, never its typed name (Cedar: "Dana's iPhone" is personal data)
        self.tag = hashlib.sha256(str(device.id).encode()).hexdigest()[:6]
        self._used_saved = 0.0
        self.names = anywhere.names(secret)
        self._adopt = adopt
        self._factory = socket_factory
        self.socket = None
        self.phones = 0
        self.peer: Peer | None = None
        self.state = "connecting"
        self._wanted = True
        self._wait = FIRST_WAIT_S
        self._mine = b""
        self._session: bytes | None = None
        self._opener: anywhere.Opener | None = None
        self._ending = False  # _end_peer closing the peer itself (no new hello then)
        self._restarted = -RESTART_GAP_S  # when a let-go session last asked the phone to link again
        self._sent = 0
        self._retry = QTimer(self, singleShot=True)
        self._retry.timeout.connect(self._make_room)  # each try makes sure the room is there (a 404 on open, Cypress)
        self._ping = QTimer(self, interval=PING_S * 1000)
        self._ping.timeout.connect(self._send_ping)
        self._called.connect(self._after_call)

    # The room -----------------------------------------------------------------------------------------------

    def start(self) -> None:
        self._wanted = True
        self._make_room()

    def _make_room(self) -> None:
        from sprigcast.core import workers

        names = self.names
        future = workers.run(lambda: _call("PUT", f"/v1/rooms/{names.room}", names.pc_token,
                                           {"pc_hash": names.pc_hash, "phone_hash": names.phone_hash}),
                             name="anywhere room")
        future.add_done_callback(lambda f: self._called.emit("put", f.result() if not f.exception() else 0))

    def _after_call(self, what: str, status: int) -> None:
        if what != "put" or not self._wanted:
            return
        if status in (200, 201):
            self._open()
            return
        self.state = "taken over" if status == 409 else "no internet"
        log.info("anywhere: phone %s's room couldn't be made (%s), trying again in %.0f s", self.tag,
                 status or "no answer", self._wait)
        self._again()

    def _again(self) -> None:
        if not self._wanted:
            return
        self._retry.start(int(self._wait * 1000))
        self._wait = min(MOST_WAIT_S, self._wait * 2) * random.uniform(0.8, 1.2)

    def _open(self) -> None:
        if not self._wanted:
            return
        from PySide6.QtNetwork import QNetworkRequest

        if self.socket is None:
            if self._factory is not None:
                self.socket = self._factory()
            else:
                from PySide6.QtWebSockets import QWebSocket

                self.socket = QWebSocket()
            self.socket.connected.connect(self._up)
            self.socket.disconnected.connect(self._down)
            self.socket.textMessageReceived.connect(self._room_text)
            self.socket.binaryMessageReceived.connect(self._frame)
        url = SERVER.replace("https://", "wss://").replace("http://", "ws://") + f"/v1/rooms/{self.names.room}/pc"
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"Authorization", f"Bearer {self.names.pc_token}".encode())
        request.setRawHeader(b"User-Agent", b"SprigCast")
        self.socket.open(request)

    def _up(self) -> None:
        self._wait = FIRST_WAIT_S
        self.state = "ready"
        self._ping.start()
        self.alert_rules()
        from sprigcast import anywhere_alerts

        self.live(bool(anywhere_alerts._state.get("live")))  # the room's idea of live is never stale (Cypress)
        log.info("anywhere: phone %s's link is ready", self.tag)

    def _down(self) -> None:
        self._ping.stop()
        self._end_peer()
        self.phones = 0
        if self._wanted:
            code = 0
            try:
                raw = self.socket.closeCode()
                code = int(getattr(raw, "value", raw) or 0)
            except (RuntimeError, TypeError, ValueError, AttributeError):
                pass
            self.state = "connecting"
            if code == 4004:  # the room ended (14 days unused): make it again
                self._make_room()
                return
            self._again()

    def _send_ping(self) -> None:
        if self.socket is not None:
            self.socket.sendTextMessage("ping")

    def _room_text(self, text: str) -> None:
        if text == "pong":
            return
        try:
            message = json.loads(text)
        except ValueError:
            return
        if not isinstance(message, dict):
            return
        n = message.get("phones") if message.get("t") == "hello" else message.get("n") if message.get(
            "t") == "phones" else None
        if isinstance(n, int):
            went_up = n > self.phones
            self.phones = n
            if n == 0:
                self._end_peer()
                self._mine = b""
            elif went_up and self.peer is None:
                self._mine = b""  # a phone (re)joined: a fresh connection, hellos first
                self._hello_out()
            # (went up with a session already made: the phone's hello beat the room's count. Ending it here made a
            # new random, so the phone linked twice in 0.6 s (Dew 01-01); its next hello replaces it anyway.)

    def _hello_out(self) -> None:
        """The PC's hello, sent on every phone hello too, with the same random until the room has no phone (Briar:
        on a reconnect the old phone socket can still count, so the count doesn't go up and no hello went out). The
        session key still changes, since the phone's random is new; the phone ignores a repeat of the same random."""
        if self.socket is not None:
            self._mine = self._mine or os.urandom(16)
            self.socket.sendBinaryMessage(anywhere.hello_frame(self.names.seal_key, anywhere.FROM_PC, self._mine))

    def alert_rules(self) -> None:
        if self.socket is not None and self.state == "ready":
            from sprigcast import anywhere_alerts

            self.socket.sendTextMessage(json.dumps({"t": "alerts", **anywhere_alerts.relay_rules()}))

    def live(self, on: bool) -> None:
        if self.socket is not None and self.state == "ready":
            self.socket.sendTextMessage(json.dumps({"t": "live", "on": bool(on)}))

    def alert(self, kind: str, details: dict) -> None:
        """A notification for the phone (the room sends it only when no phone is open)."""
        if kind not in ALERT_KINDS or self.socket is None or self.state != "ready":
            return
        note = anywhere.seal_alert(self.secret, kind, details, int(time.time()))
        self.socket.sendTextMessage(json.dumps({"t": "alert", "kind": kind, "note": note}))
        log.info("anywhere: %s alert for phone %s", kind, self.tag)

    # The phone's sealed stream ------------------------------------------------------------------------------

    def _frame(self, data) -> None:
        frame = bytes(data)
        now = time.time()
        if now - self._used_saved >= 60:  # a disk write at most once a minute (Cypress)
            self._used_saved = now
            _settings().setValue(USED_KEY + self.device.id, int(now))
        if frame[4:5] == anywhere.HELLO:
            theirs = anywhere.open_hello(self.names.seal_key, anywhere.FROM_PHONE, frame)
            if theirs is None:
                return
            self._end_peer()  # the phone started over: so does this side's session
            self.phones = max(self.phones, 1)  # its hello says a phone is there, even before the room's count
            self._hello_out()
            self._session = anywhere.session_key(self.names.seal_key, self._mine, theirs)
            self._opener = anywhere.Opener(self._session, anywhere.FROM_PHONE)
            self._sent = 0
            self.peer = Peer(self)
            self._adopt(self.peer, self.device)  # the control server sends its hello through the peer
            return
        if self._opener is None or self.peer is None:
            return
        text = self._opener.open(frame)
        if text is not None:
            self.peer.textMessageReceived.emit(text)

    def send_text(self, text: str) -> None:
        if self._session is None or self.socket is None or not self.phones:
            return
        self._sent += 1
        self.socket.sendBinaryMessage(anywhere.seal(self._session, anywhere.FROM_PC, self._sent, text))

    def peer_closed(self, peer: Peer) -> None:
        if peer is not self.peer:
            return
        self.peer, self._session, self._opener = None, None, None
        now = time.monotonic()
        if not self._ending and self.phones and self.socket is not None and now - self._restarted >= RESTART_GAP_S:
            self._restarted = now  # at most once per RESTART_GAP_S: a session refused at once can't loop
            # The control server let the phone's session go while the room is still up: a new PC hello (new random)
            # tells the phone to start over, instead of it talking to nobody (Dew 01-01 run C).
            log.info("anywhere: phone %s's session ended on the PC, asking it to link again", self.tag)
            self._mine = b""
            self._hello_out()

    def _end_peer(self) -> None:
        peer = self.peer
        if peer is not None:
            self._ending = True
            try:
                peer.close(1001)
            finally:
                self._ending = False
        self._session, self._opener = None, None

    def stop(self, drop_room: bool) -> None:
        self._wanted = False
        self._retry.stop()
        self._ping.stop()
        self._end_peer()
        if self.socket is not None:
            self.socket.close()
        if drop_room:
            from sprigcast.core import workers

            names = self.names
            workers.run(lambda: _call("DELETE", f"/v1/rooms/{names.room}", names.pc_token), name="anywhere drop")


class Links(QObject):
    """Every phone's link, kept in step with the switches and the paired devices."""

    changed = Signal()

    def __init__(self, server, socket_factory=None):
        super().__init__()
        self.server = server
        self.links: dict[str, Link] = {}
        self._factory = socket_factory
        self._idle = QTimer(self, interval=15 * 60 * 1000)
        self._idle.timeout.connect(self._check_idle)

    def _devices(self) -> list:
        pairing = getattr(self.server, "pairing", None)
        return list(pairing.devices) if pairing is not None else []

    def sync(self) -> None:
        """Start a link for each phone with the switch on, stop the others (a removed phone's too)."""
        wanted = {d.id: d for d in self._devices() if is_on(d.id)}
        for device_id in [i for i in self.links if i not in wanted]:
            self.links.pop(device_id).stop(drop_room=True)
            _set(device_id, False)
        for device_id, device in wanted.items():
            if device_id not in self.links:
                secret = load_secret(device_id)
                if secret is not None:
                    link = self.links[device_id] = Link(device, secret, self.server.adopt_anywhere, self._factory)
                    link.start()
        if self.links:
            self._idle.start()
        else:
            self._idle.stop()
        self.changed.emit()

    def set_on(self, device_id: str, on: bool) -> None:
        name = next((d.name for d in self._devices() if d.id == device_id), "a phone")
        _set(device_id, on)
        log.info("anywhere: Control From Anywhere %s for %s", "on" if on else "off", name)
        if not on and device_id in self.links:
            self.links.pop(device_id).stop(drop_room=True)
        self.sync()

    def state(self, device_id: str) -> str:
        link = self.links.get(device_id)
        if link is None:
            return "off"
        return "in use" if link.phones else link.state

    def alert(self, kind: str, details: dict) -> None:
        for link in self.links.values():
            link.alert(kind, details)

    def alert_rules(self) -> None:
        """Phone Alerts settings the relay keeps: whether it sends PC Offline, and how soon the same kind again."""
        for link in self.links.values():
            link.alert_rules()

    def live(self, on: bool) -> None:
        for link in self.links.values():
            link.live(on)

    def _check_idle(self) -> None:
        now = time.time()
        for device_id, link in list(self.links.items()):
            used = int(_settings().value(USED_KEY + device_id, now) or now)
            if not link.phones and now - used > IDLE_OFF_S:
                log.info("anywhere: phone %s unused for 12 hours, Control From Anywhere turned off", link.tag)
                self.set_on(device_id, False)

    def stop(self) -> None:
        for link in self.links.values():
            link.stop(drop_room=False)
        self.links.clear()


CHAT_EVERY_S = 1.5  # away from home chat goes out at most this often (the relay's free plan: 1 to 2 s, Cypress)
CHAT_MOST = 40  # chat lines in one frame; a flood's older ones are counted (skipped), not sent
NOT_AWAY = frozenset({"meters"})  # about 15 frames a second: home network only


class ChatBatch:
    """The chat events for one away phone, gathered into one frame (chat.batch): the first line after a quiet spell
    goes at once, the next ones together every CHAT_EVERY_S, in the order they came."""

    def __init__(self, send: Callable[[list[dict], int], None], parent: QObject | None = None):
        self._send = send
        self._held: list[dict] = []
        self._skipped = 0
        self._timer = QTimer(parent, singleShot=True, interval=round(CHAT_EVERY_S * 1000))
        self._timer.timeout.connect(self.flush)

    def add(self, event: dict) -> None:
        self._held.append(event)
        if event.get("event") == "chat.received" and sum(e["event"] == "chat.received" for e in self._held) > CHAT_MOST:
            self._held.remove(next(e for e in self._held if e["event"] == "chat.received"))
            self._skipped += 1
        if not self._timer.isActive():
            self.flush()

    def flush(self) -> None:
        if not self._held:
            return
        held, self._held, skipped, self._skipped = self._held, [], self._skipped, 0
        self._timer.start()
        self._send(held, skipped)


def make_session(native, pairing, device, peer=None):
    """The control session for a phone linked from anywhere: it must sign in with its own paired key (inside the
    sealed stream, as at home), and every action it asks goes through the allow-list first."""
    import secrets

    from sprigcast.control.native import NativeSession

    class AnywhereSession(NativeSession):
        anywhere = True
        chat: ChatBatch | None = None  # with a link to send on (peer): chat goes out in batches

        def event(self, name: str, data: dict[str, Any]) -> str | None:
            from sprigcast.control.native import event_group

            text = super().event(name, data)
            if text is None or self.chat is None or event_group(name) != "chat":
                return text
            self.chat.add(json.loads(text))
            return None

        def send_chat(self, events: list[dict], skipped: int) -> None:
            data = {"events": events, "skipped": skipped}
            text = super().event("chat.batch", data) if self.wants("chat") else json.dumps(
                {"event": "chat.batch", **({"group": "chat", "data": data} if self.api_version >= 1 else data)})
            peer.sendTextMessage(text)

        def _set_events(self, wanted: Any) -> None:
            super()._set_events(wanted)
            self.unknown_events += sorted(self.events & NOT_AWAY)
            self.events -= NOT_AWAY
            self.event_names -= NOT_AWAY

        def wants(self, group: str) -> bool:
            # Meters come ~15 a second: over the relay they'd crowd out replies (Cypress). Peek's peek.get carries
            # the last peaks instead, every 2 seconds while its screen is open.
            return group != "meters" and super().wants(group)

        def receive(self, text: str):
            if self.welcomed:
                try:
                    message = json.loads(text)
                except ValueError:
                    message = None
                if isinstance(message, dict):
                    if self.api_version >= 1:
                        from sprigcast.control.native import flat

                        message = flat(message)
                    refused = anywhere.refusal(message)
                    if refused is not None:
                        self.may_change = False
                        self.asked = [str(message.get("do", "steps"))]
                        yield self._shaped(json.dumps(refused))
                        return
            yield from super().receive(text)

    # A password nobody knows: the paired key is then the only way in (no password set at home lets any app in).
    session = AnywhereSession(api=native, password=secrets.token_urlsafe(24), keys=[device.key], pairing=None)
    if peer is not None:
        session.chat = ChatBatch(session.send_chat, peer)
    return session


RESTART_GAP_S = 20  # a session the PC let go asks the phone to link again at most this often
ASK_S = 60  # how long "Control From Anywhere?" waits on the PC for an answer
_asks: dict[str, dict] = {}  # device id -> {"state": waiting|declined, "at", "card"}: phone.anywhere {"on": true}


def register_actions(links: Links) -> None:
    """phone.anywhere: a paired phone, on the home network, reads its own switch and gets its secret while it's on
    ({"on": false} turns it off from the phone). {"on": true} asks the person at the PC first ("Control From
    Anywhere?", Turn On / Not Now): the answer is waiting until they pick, so the phone asks again every 2 s; Not
    Now, Esc or 60 s unanswered is declined. The phone's setup page uses it, so nobody has to find the switch."""
    from sprigcast.control.native import ApiError, register_action
    from sprigcast.control.who import asker_home

    def _close(card) -> None:
        try:
            if card is not None:
                card.reject()
        except RuntimeError:  # gone with its window
            pass

    def _ask(api, device, now: float) -> dict:
        ask = _asks.get(device.id)
        if ask is not None and ask["state"] == "waiting" and now - ask["at"] > ASK_S:
            ask["state"] = "declined"
            _close(ask.get("card"))
        if ask is None:
            show = getattr(getattr(api, "host", None), "ask_anywhere_on", None)
            if show is None:
                raise ApiError("not_allowed", "Turn on Control From Anywhere on the PC (Tools › Phone & Guests).")
            ask = _asks[device.id] = {"state": "waiting", "at": now, "card": None}

            def answered(yes: bool, ask=ask, device=device) -> None:
                if ask["state"] != "waiting":
                    return  # too late: it already said declined
                if not yes:
                    ask["state"] = "declined"
                    log.info("anywhere: Control From Anywhere not turned on (Not Now)")
                    return
                _asks.pop(device.id, None)
                links.set_on(device.id, True)

            ask["card"] = show(device.name or "Your phone", answered)
            return {"on": False, "waiting": True}
        if ask["state"] == "waiting":
            return {"on": False, "waiting": True}
        del _asks[device.id]
        raise ApiError("declined", "Control From Anywhere wasn't turned on (Not Now was picked, or no one answered).")

    def run(api, data):
        if not asker_home():
            raise ApiError("home_only", "That only works on your home network.")
        session = getattr(api, "caller", None)
        key = getattr(session, "key", "")
        device = next((d for d in links._devices() if key and d.key == key), None)
        if device is None:
            raise ApiError("not_paired", "Only a paired phone has Control From Anywhere.")
        if data.get("on") is False and is_on(device.id):
            links.set_on(device.id, False)
        if data.get("on") is True and not is_on(device.id):
            return _ask(api, device, time.monotonic())
        _asks.pop(device.id, None)
        on = is_on(device.id)
        return {"on": on, "secret": secret_text(device.id) if on else None, "server": SERVER}

    register_action("phone.anywhere", "A paired phone's Control From Anywhere: whether it's on, and its secret "
                    "while it is (home network only). on: false turns it off; on: true asks on the PC first "
                    "(answers waiting: ask again every 2 s until on, or declined).",
                    {"on": "?false turns it off, true asks the PC to turn it on"}, run)
