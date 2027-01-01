"""Writing in your TikTok LIVE chat through TikFinity, with no Streamer.bot (user 2026-12-16: "no dont want to use
streamerbot", "need a way to bypass").

TikFinity posts in TikTok chat with its own chatbot (its Chatbot page, signed in with your TikTok). It takes lines to
post only from Streamer.bot: TikFinity connects to Streamer.bot's WebSocket server (TikFinity → Setup → Streamer.bot
Connection, 127.0.0.1:8080 by default) and posts what arrives there as a General/Custom event whose data is
{"action": "sendChatbotMessage", "args": {"message": ...}} (TikFinity's chatbot page: "Allow Streamer.bot to push
messages to TikFinity"). So SprigCast answers on that address the way Streamer.bot does, and nothing else is needed.
Checked live on the user's PC (2026-12-16 7:48 PM CT): TikFinity connected, the line showed in TikTok chat from the
streamer's account. The same words sent without the event wrapper are dropped by TikFinity.

What TikFinity asks, and what this answers (only what it needs; anything else is a plain "ok"):
* Hello on connect (Streamer.bot's greeting with its info);
* GetInfo -> the info; GetEvents -> {"General": ["Custom"]}; Subscribe -> the events asked for; GetActions -> none;
* DoAction (TikFinity's own alerts running a Streamer.bot action) -> "ok", nothing done: SprigCast already reads
  every TikTok event from TikFinity's feed (chat/tikfinity.py), so acting on these too would count them twice.

TikFinity connects only when it needs Streamer.bot (an alert with a Streamer.bot action, or Test Connection) and then
stays. Lines wait (up to WAIT_S) until it's there.

Light and safe: off unless you turn on "Send TikTok chat" in Tools → TikFinity (it takes Streamer.bot's port, so
someone who still uses Streamer.bot keeps it); one small server on 127.0.0.1 on Qt's event loop; at most
RATE_COUNT lines every RATE_S seconds (TikFinity's own spam limit, so TikTok doesn't filter them); each line at most
TEXT_MAX characters (TikTok's comment limit; the Chat Bot splits longer ones, user 2026-12-16 "makes sure they follow
the character limit"). TikFinity sends each posted line back as chat from your account: is_echo() lets the reader
leave those out so the Chat Bot never answers itself.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone

from PySide6.QtCore import QObject, QSettings, QTimer

log = logging.getLogger(__name__)

SEND_SETTING = "tikfinity/send"
PORT_SETTING = "tikfinity/send_port"
PORT = 8080  # Streamer.bot's own default, which TikFinity is set to already
TEXT_MAX = 150  # TikTok LIVE comments
RATE_COUNT, RATE_S = 2, 15.0  # TikFinity's chatbot spam limit (its default)
WAIT_S = 120.0  # a line waits this long for TikFinity to connect (the first chat or alert of a LIVE), then it's dropped
QUEUE_MOST = 12
ECHO_S = 30.0
TICK_MS = 500
TELL_AGAIN_S = 3600.0  # the streamer hears that TikTok lines aren't getting out at most this often, while it lasts
LOOK_S = 15.0  # while TikFinity is closed: how often it's tried for a waiting viewer, and the LIVE looked at
CLOSED = "TikFinity isn't open, so SprigCast can't read or answer TikTok chat. Open TikFinity on this PC."
UNLINKED = "TikFinity isn't linked for sending. In its Setup, click Test Connection under Streamer.bot."
PORT_TAKEN = "The Streamer.bot port is taken. Close Streamer.bot or pick another port in Tools › Chat › TikFinity."

STATUS = ["off"]  # "off", "waiting" (no TikFinity yet), "connected", "error: ..."
_QUEUE: deque = deque()  # (text, when) waiting to go out; any thread puts, the window's thread takes
_LOCK = threading.Lock()
_SENT: deque = deque(maxlen=40)  # (text, when) posted lately: TikFinity echoes them back as chat
_SERVER: list = [None]
ON_LOST: list = [None]  # fn(why), from any thread: the window tells the streamer TikTok lines aren't getting out
_TRY = [False]  # a line found TikFinity closed: try it again soon, not at the end of the reader's long wait
_TOLD: dict[str, float] = {}  # why -> when that was last told; empty again once a line goes out
INFO = {"instanceId": str(uuid.uuid4()), "name": "Streamer.bot", "os": "windows", "osVersion": "",
        "version": "0.2.5", "source": "websocketServer"}
EVENTS = {"General": ["Custom"]}


def wanted() -> bool:
    """On in Tools → TikFinity (off unless turned on)."""
    return QSettings().value(SEND_SETTING, False, type=bool)


def set_wanted(on: bool) -> None:
    QSettings().setValue(SEND_SETTING, bool(on))
    sync()


def port() -> int:
    try:
        return max(0, min(65535, int(QSettings().value(PORT_SETTING, PORT))))  # 0: any free one (tests)
    except (TypeError, ValueError):
        return PORT


def set_port(value: int) -> None:
    QSettings().setValue(PORT_SETTING, int(value))
    if _SERVER[0] is not None:
        _SERVER[0].stop()
        _SERVER[0] = None
    sync()


def ready() -> bool:
    """TikTok chat can be written in (both switches on): the Chat Bot offers TikTok then."""
    from sprigcast.chat import tikfinity

    return tikfinity.enabled() and wanted()


def clip(text: str) -> str:
    """One line as TikTok takes it: spaces tidied, at most TEXT_MAX characters."""
    return " ".join(str(text or "").split())[:TEXT_MAX]


def blocked() -> str:
    """Why a line can't go out now, in the streamer's words; "" when it can, or may soon. New Year live, 2026-12-31:
    TikFinity was closed for the whole LIVE, 18 lines waited 2 minutes each and were dropped, and nobody was told."""
    from sprigcast.chat import tikfinity

    server = _SERVER[0]
    if server is not None and server.clients:
        return ""
    if STATUS[0].startswith("error"):
        return PORT_TAKEN
    return CLOSED if tikfinity.STATUS[0] == f"offline: {tikfinity.NOT_OPEN}" else ""


def lost(why: str) -> None:
    """TikTok lines aren't getting out (any thread): the streamer is told, once per TELL_AGAIN_S while it lasts."""
    now = time.monotonic()
    _TRY[0] = True
    with _LOCK:
        if now - _TOLD.get(why, -1e9) < TELL_AGAIN_S:
            return
        _TOLD[why] = now
    log.info("tiktok send: the streamer is told lines aren't getting out (%s)",
             {CLOSED: "TikFinity isn't open", UNLINKED: "TikFinity hasn't linked", PORT_TAKEN: "the port is taken"}
             .get(why, "another reason"))
    if ON_LOST[0] is not None:
        ON_LOST[0](why)


def say(text: str) -> bool:
    """Queue one line for TikTok chat (any thread). False when sending is off."""
    text = clip(text)
    if not text or not ready():
        return False
    with _LOCK:
        _QUEUE.append((text, time.monotonic()))
        while len(_QUEUE) > QUEUE_MOST:
            _QUEUE.popleft()
    return True


def is_echo(text: str, now: float | None = None) -> bool:
    """A chat line that is one SprigCast just posted, coming back from TikFinity (each echo counts once)."""
    now = time.monotonic() if now is None else now
    text = clip(text)
    with _LOCK:
        for n, (said, at) in enumerate(_SENT):
            if said == text and now - at <= ECHO_S:
                del _SENT[n]
                log.info("tiktok send: the line showed in TikTok chat")  # TikFinity read it back: it's there
                return True
    return False


def wrap(text: str) -> str:
    """The line as Streamer.bot broadcasts it to TikFinity (a General/Custom event)."""
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    return json.dumps({"timeStamp": stamp, "event": {"source": "General", "type": "Custom"},
                       "data": {"action": "sendChatbotMessage", "args": {"message": clip(text)}}})


def answer(raw: str) -> str | None:
    """Streamer.bot's answer to one request from TikFinity, or None (not a request)."""
    try:
        request = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(request, dict) or not request.get("request"):
        return None
    kind, out = str(request.get("request")), {"id": request.get("id"), "status": "ok"}
    if kind == "GetInfo":
        out["info"] = INFO
    elif kind == "GetEvents":
        out["events"] = EVENTS
    elif kind == "Subscribe":
        asked = request.get("events") if isinstance(request.get("events"), dict) else {}
        out["events"] = {k: v for k, v in asked.items() if k in EVENTS} or EVENTS
    elif kind == "GetActions":
        out["actions"], out["count"] = [], 0
    return json.dumps(out)


def hello() -> str:
    return json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(), "session": INFO["instanceId"],
                       "request": "Hello", "info": INFO,
                       "authentication": None})


def _alive(obj) -> bool:
    """The Qt object behind a Python wrapper still exists."""
    try:
        import shiboken6

        return shiboken6.isValid(obj)
    except Exception:  # noqa: BLE001
        return True


class TikFinitySender(QObject):
    """The Streamer.bot-like server TikFinity connects to (the window's thread)."""

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.server = None
        self.clients: list = []
        self.times: deque = deque()
        self.looked = -1e9
        self.tick = QTimer(self)
        self.tick.setInterval(TICK_MS)
        self.tick.timeout.connect(self.drain)

    def start(self) -> bool:
        from PySide6.QtNetwork import QHostAddress
        from PySide6.QtWebSockets import QWebSocketServer

        self.server = QWebSocketServer("SprigCast", QWebSocketServer.SslMode.NonSecureMode, self)
        if not self.server.listen(QHostAddress(QHostAddress.SpecialAddress.LocalHost), port()):
            why = self.server.errorString() or "in use"
            STATUS[0] = f"error: port {port()} is taken (is Streamer.bot open?)"
            log.info("tiktok send: can't listen on port %d (%s)", port(), why)
            self.server.deleteLater()
            self.server = None
            return False
        self.server.newConnection.connect(self._accept)
        STATUS[0] = "waiting"
        self.tick.start()
        log.info("tiktok send: waiting for TikFinity on port %d", port())
        return True

    def stop(self) -> None:
        self.tick.stop()
        clients, self.clients = list(self.clients), []
        for client in clients:
            if not _alive(client):
                continue
            try:
                client.disconnected.disconnect()
            except (RuntimeError, TypeError):
                pass
            client.abort()
            client.deleteLater()
        if self.server is not None:
            self.server.close()
            self.server.deleteLater()
            self.server = None
        with _LOCK:
            _QUEUE.clear()
        STATUS[0] = "off"

    def _accept(self) -> None:
        while self.server is not None and self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            self.clients.append(client)
            client.textMessageReceived.connect(lambda raw, c=client: self._request(c, raw))
            client.disconnected.connect(lambda c=client: self._gone(c))
            client.setProperty("since", time.monotonic())
            client.sendTextMessage(hello())
            STATUS[0] = "connected"
            log.info("tiktok send: TikFinity connected")

    def _request(self, client, raw: str) -> None:
        reply = answer(raw)
        if reply is not None:
            client.sendTextMessage(reply)

    def _gone(self, client) -> None:
        if client in self.clients:
            self.clients.remove(client)
            since = client.property("since") if _alive(client) else None
            held = f" after {time.monotonic() - since:.0f} s" if isinstance(since, (int, float)) else ""
            log.info("tiktok send: TikFinity let go of the link%s (it links again on its next alert or Test Connection)",
                     held)  # Dew 2026-12-18: a drop showed only as a second "connected"
            if _alive(client):  # on quit Qt has already deleted it with the server (build 17, 2026-12-16)
                client.deleteLater()
        if not self.clients and self.server is not None and _alive(self.server):
            STATUS[0] = "waiting"

    def _look(self) -> None:
        """TikFinity isn't linked: closed while you're live on TikTok, you hear it before a viewer's answer is lost;
        and a line that found it closed has it tried again now."""
        if blocked() != CLOSED:
            return
        from sprigcast import chat_extras
        from sprigcast.chat import tikfinity

        if "tiktok" in (chat_extras.live_places() or ()):
            lost(CLOSED)
        if _TRY[0]:
            _TRY[0] = False
            tikfinity.poke()

    def drain(self, now: float | None = None) -> int:
        """Send what's waiting while TikFinity is there, inside the rate limit. Returns how many went."""
        now = time.monotonic() if now is None else now
        while self.times and now - self.times[0] >= RATE_S:
            self.times.popleft()
        sent = dropped = 0
        with _LOCK:
            while _QUEUE and now - _QUEUE[0][1] > WAIT_S:
                text, at = _QUEUE.popleft()
                dropped += 1
                log.info("tiktok send: a line waited %.0f s for TikFinity and was dropped (%d characters)",
                         now - at, len(text))
            while _QUEUE and self.clients and len(self.times) < RATE_COUNT:
                text, _at = _QUEUE.popleft()
                frame = wrap(text)
                for client in self.clients:
                    client.sendTextMessage(frame)
                self.times.append(now)
                _SENT.append((text, now))
                sent += 1
            if sent:
                _TOLD.clear()
        if dropped and not self.clients:
            lost(blocked() or UNLINKED)
        if not self.clients and now - self.looked >= LOOK_S:
            self.looked = now
            self._look()
        if sent:
            log.info("tiktok send: %d line%s handed to TikFinity", sent, "" if sent == 1 else "s")
        return sent


def sync() -> None:
    """Start or stop the server to match the switches (the window's thread)."""
    on = ready()
    if on and _SERVER[0] is None:
        sender = TikFinitySender()
        if sender.start():
            _SERVER[0] = sender
        else:
            sender.deleteLater()
    elif not on and _SERVER[0] is not None:
        _SERVER[0].stop()
        _SERVER[0].deleteLater()
        _SERVER[0] = None
        log.info("tiktok send: stopped")
