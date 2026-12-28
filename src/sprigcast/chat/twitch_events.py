"""Your Twitch channel's events (follows, subs, gifts, cheers, raids, channel point redemptions, live/offline),
live, over Twitch EventSub's WebSocket, into the shared stream events (sprigcast.events.EVENTS).

One connection, opened only while something wants events and Twitch is connected; it runs on Qt's event loop (no
thread of its own) and Twitch only says something when something happens, plus a keepalive about every 30 s. The
subscriptions are asked for once per connection on a short helper thread, as your own account (Connect Twitch).
Kinds whose permission your sign-in predates are left out and the status says to connect Twitch again once.
"""

from __future__ import annotations

import json
import logging
import threading

from PySide6.QtCore import QObject, QTimer, QUrl, Signal

from sprigcast.events import EVENTS, from_twitch

log = logging.getLogger(__name__)

URL = "wss://eventsub.wss.twitch.tv/ws?keepalive_timeout_seconds=30"
BACKOFF = (2, 4, 8, 15, 30, 60)
# The sign-in expired: the link isn't opened again until Twitch is connected again, looked at every
# EXPIRED_LOOK_S without the network (twitch_auth.renew_refused). It reconnected about once a minute all night,
# and 3,386 of the day's 8,390 log lines were "not followed (Twitch sign-in expired...)" (owner's PC, build 18).
EXPIRED = "the Twitch sign-in expired: connect Twitch again in Settings › Going Live › Destinations"
EXPIRED_LOOK_S = 30
READ_FOLLOWERS = "moderator:read:followers"
READ_SUBS = "channel:read:subscriptions"
READ_BITS = "bits:read"
REDEMPTIONS = ("channel:read:redemptions", "channel:manage:redemptions")  # either one reads redemptions

# (type, version, condition key -> "uid", the permission it needs: None, a scope, or a tuple of any-of scopes)
WANTED = (
    ("channel.follow", "2", ("broadcaster_user_id", "moderator_user_id"), READ_FOLLOWERS),
    ("channel.subscribe", "1", ("broadcaster_user_id",), READ_SUBS),
    ("channel.subscription.message", "1", ("broadcaster_user_id",), READ_SUBS),
    ("channel.subscription.gift", "1", ("broadcaster_user_id",), READ_SUBS),
    ("channel.cheer", "1", ("broadcaster_user_id",), READ_BITS),
    ("channel.raid", "1", ("to_broadcaster_user_id",), None),
    ("channel.channel_points_custom_reward_redemption.add", "1", ("broadcaster_user_id",), REDEMPTIONS),
    ("stream.online", "1", ("broadcaster_user_id",), None),
    ("stream.offline", "1", ("broadcaster_user_id",), None),
)
# Only Sprouts use these: a sign-in from before their permission leaves them out, and nothing asks to connect Twitch
# again but the Sprout that waits for one (sprouts.when_needs).
EXTRA = (
    ("channel.ad_break.begin", "1", ("broadcaster_user_id",), "channel:read:ads"),
    ("channel.hype_train.begin", "2", ("broadcaster_user_id",), "channel:read:hype_train"),
)


# What waits on you as a moderator (chat/twitch_mod.py). Asked as moderator too ("uid" in both keys: your own chat). A
# sign-in from before these leaves them out quietly; the Moderation page says to connect Twitch again once.
MANAGE_WARNINGS = ("moderator:read:warnings", "moderator:manage:warnings")
UNBANS = ("moderator:read:unban_requests", "moderator:manage:unban_requests")
MODERATION = (
    ("automod.message.hold", "2", ("broadcaster_user_id", "moderator_user_id"), "moderator:manage:automod"),
    ("automod.message.update", "2", ("broadcaster_user_id", "moderator_user_id"), "moderator:manage:automod"),
    ("channel.unban_request.create", "1", ("broadcaster_user_id", "moderator_user_id"), UNBANS),
    ("channel.unban_request.resolve", "1", ("broadcaster_user_id", "moderator_user_id"), UNBANS),
    ("channel.suspicious_user.message", "1", ("broadcaster_user_id", "moderator_user_id"),
     "moderator:read:suspicious_users"),
    ("channel.suspicious_user.update", "1", ("broadcaster_user_id", "moderator_user_id"),
     "moderator:read:suspicious_users"),
    ("channel.warning.send", "1", ("broadcaster_user_id", "moderator_user_id"), MANAGE_WARNINGS),
    ("channel.warning.acknowledge", "1", ("broadcaster_user_id", "moderator_user_id"), MANAGE_WARNINGS),
    # The mod log: every one of these, read or manage (a list = all of)
    ("channel.moderate", "2", ("broadcaster_user_id", "moderator_user_id"), [
        ("moderator:read:blocked_terms", "moderator:manage:blocked_terms"),
        ("moderator:read:chat_settings", "moderator:manage:chat_settings"), UNBANS,
        ("moderator:read:banned_users", "moderator:manage:banned_users"),
        ("moderator:read:chat_messages", "moderator:manage:chat_messages"), MANAGE_WARNINGS,
        ("moderator:read:moderators", "channel:manage:moderators"), ("moderator:read:vips", "channel:manage:vips")]),
)
MODERATION_KINDS = frozenset(kind for kind, *_ in MODERATION)
# One poll everywhere and Twitch predictions (chat/polls.py)
READ_POLLS = ("channel:read:polls", "channel:manage:polls")
READ_PREDICTIONS = ("channel:read:predictions", "channel:manage:predictions")
VOTES = (
    *(("channel.poll." + w, "1", ("broadcaster_user_id",), READ_POLLS) for w in ("begin", "progress", "end")),
    *(("channel.prediction." + w, "1", ("broadcaster_user_id",), READ_PREDICTIONS)
      for w in ("begin", "progress", "lock", "end")),
)
VOTE_KINDS = frozenset(kind for kind, *_ in VOTES)
# Your own raid of another channel: no stream event of ours, it goes straight to the Chat Bot's Stream Helpers
# (chat_aids.raided_out: "We're raiding ..."), which stay quiet until that's turned on.
RAID_OUT = ("channel.raid", "1", ("from_broadcaster_user_id",), None)


def allowed(need, scopes: set[str]) -> bool:
    """need: None, a scope, a tuple of any-of scopes, or a list of those that must all be allowed."""
    if need is None:
        return True
    if isinstance(need, list):
        return all(allowed(n, scopes) for n in need)
    return any(s in scopes for s in ((need,) if isinstance(need, str) else need))


def subscriptions(user_id: str, scopes: set[str]) -> tuple[list[dict], list[str]]:
    """(the subscription bodies to ask for, the kinds left out because the sign-in lacks their permission)."""
    bodies, missing = [], []
    for kind, version, keys, need in WANTED:
        if not allowed(need, scopes):
            missing.append(kind)
            continue
        bodies.append({"type": kind, "version": version, "condition": {k: user_id for k in keys}})
    bodies += [{"type": kind, "version": version, "condition": {k: user_id for k in keys}}
               for kind, version, keys, need in EXTRA + MODERATION + VOTES if allowed(need, scopes)]
    kind, version, keys, _need = RAID_OUT
    bodies.append({"type": kind, "version": version, "condition": {k: user_id for k in keys}})
    return bodies, missing


def _raided_out(event: dict) -> None:
    """You raided a channel. Never raises."""
    try:
        from sprigcast import chat_aids

        chat_aids.one().raided_out(str(event.get("to_broadcaster_user_name") or ""),
                                   str(event.get("to_broadcaster_user_login") or ""))
    except Exception:
        log.debug("twitch events: a raid out couldn't be told", exc_info=True)


def missing_words(missing: list[str]) -> str:
    words = []
    for kind, word in (("channel.follow", "follows"), ("channel.subscribe", "subs"), ("channel.cheer", "bits"),
                       ("channel.channel_points_custom_reward_redemption.add", "redemptions")):
        if kind in missing:
            words.append(word)
    return ", ".join(words[:-1]) + (" and " if len(words) > 1 else "") + words[-1] if words else "everything"


def _subscribe(session_id: str, done) -> None:
    """On a helper thread: ask Twitch for every event your sign-in allows, on this session. done(missing, error)."""
    from sprigcast.output import twitch_auth

    try:
        tokens = twitch_auth._load() or {}
        scopes = set(tokens.get("scope") or [])
        bodies, missing = subscriptions(str(tokens.get("user_id") or ""), scopes)
        failed = []
        for body in bodies:
            sent = {**body, "transport": {"method": "websocket", "session_id": session_id}}
            try:
                twitch_auth.helix_send("POST", lambda uid: "/eventsub/subscriptions", sent)
            except twitch_auth.TwitchAuthError as exc:
                if twitch_auth.renew_refused():  # expired: the rest would only fail the same way, one line each
                    log.info("twitch events: nothing followed (%s)", exc)
                    done(missing, EXPIRED)
                    return
                log.info("twitch events: %s not followed (%s)", body["type"], exc)
                failed.append(body["type"])
        done(missing, "" if len(failed) < len(bodies) or not bodies else "Twitch turned the events down")
        from sprigcast.chat import twitch_mod

        twitch_mod.on_link_up(scopes)  # unban requests that came while SprigCast was shut
    except Exception as exc:  # noqa: BLE001 (signed out meanwhile, no network...)
        log.info("twitch events: subscribing failed (%s)", exc)
        done([], str(exc) or "couldn't ask Twitch")


class TwitchEvents(QObject):
    """`start()` / `stop()`. Pushes each event to EVENTS on the UI thread."""

    status = Signal(str)  # "connecting", "live", "live (connect Twitch again for ...)", "offline: why"
    _subscribed = Signal(list, str, str)  # from the helper thread: missing, error, the session it was for

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.socket = None
        self.state = "off"
        self.missing: list[str] = []
        self._wanted = False
        self._tries = 0
        self._url = URL
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self._open)
        self._quiet = QTimer(self)  # no keepalive for a while: the link is dead
        self._quiet.setSingleShot(True)
        self._quiet.setInterval(45 * 1000)
        self._quiet.timeout.connect(lambda: self._dropped("no word from Twitch"))
        self._subscribed.connect(self._on_subscribed)
        self._old = None  # the socket being replaced on a session_reconnect
        self._session = ""  # the session id Twitch welcomed the open link with

    def start(self) -> None:
        if self._wanted:
            return
        self._wanted, self._tries, self._url = True, 0, URL
        self._open()

    def stop(self) -> None:
        self._wanted = False
        self._retry.stop()
        self._quiet.stop()
        for socket in (self.socket, self._old):
            self._close(socket)
        self.socket = self._old = None
        self._say("off")

    def _say(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.status.emit(state)

    @staticmethod
    def _close(socket) -> None:
        if socket is None:
            return
        try:
            socket.disconnected.disconnect()
        except (RuntimeError, TypeError):
            pass
        socket.close()
        socket.deleteLater()

    def _open(self) -> None:
        from PySide6.QtWebSockets import QWebSocket

        from sprigcast.output import twitch_auth

        if not self._wanted:
            return
        if twitch_auth.renew_refused():
            if self.state != f"offline: {EXPIRED}":
                log.info("twitch events: waiting until Twitch is connected again (the sign-in expired)")
            self._say(f"offline: {EXPIRED}")
            self._retry.start(EXPIRED_LOOK_S * 1000)
            return
        self._say("connecting")
        socket = QWebSocket()
        socket.disconnected.connect(lambda s=socket: self._dropped("disconnected") if s is self.socket else None)
        socket.textMessageReceived.connect(lambda text, s=socket: self._on_text(s, text))
        self.socket = socket
        socket.open(QUrl(self._url))
        self._quiet.start()

    def _dropped(self, why: str) -> None:
        self._close(self._old)
        self._old = None
        socket, self.socket = self.socket, None
        if socket is not None:
            try:
                socket.disconnected.disconnect()
            except (RuntimeError, TypeError):
                pass
            socket.abort()
            socket.deleteLater()
        self._quiet.stop()
        self._url = URL
        self._session = ""
        if not self._wanted:
            return
        wait = BACKOFF[min(self._tries, len(BACKOFF) - 1)]
        self._tries += 1
        log.info("twitch events (%s); retrying in %d s", why, wait)
        self._say(f"offline: {why}")
        self._retry.start(wait * 1000)

    def _on_text(self, socket, text: str) -> None:
        try:
            message = json.loads(text)
        except ValueError:
            return
        self.handle(message, socket)

    def handle(self, message: dict, socket=None) -> None:
        meta = message.get("metadata") or {}
        payload = message.get("payload") or {}
        kind = meta.get("message_type")
        if socket is not None and socket is not self.socket:
            if socket is self._old and kind == "notification":
                pass  # the old link may still hand over a last event before it closes
            else:
                return
        self._quiet.start()
        if kind == "session_welcome":
            session = payload.get("session") or {}
            if self._old is not None:  # a reconnect: Twitch moved the subscriptions over itself
                self._close(self._old)
                self._old = None
                self._say("live" if not self.missing else self.state)
                return
            # (the back-off restarts only once subscribing worked: with a lost sign-in nothing subscribes, Twitch
            # closes the link ~10 s later, and it retried every 12 s all night, 2,230 times; Dew's PC, 2026-12-10)
            session_id = str(session.get("id") or "")
            self._session = session_id
            threading.Thread(target=_subscribe,
                             args=(session_id, lambda missing, error: self._subscribed.emit(missing, error, session_id)),
                             name="twitch-events", daemon=True).start()
        elif kind == "session_reconnect":  # Twitch is moving us: open the new link, keep the old until it welcomes
            url = str((payload.get("session") or {}).get("reconnect_url") or "")
            if url.startswith("wss://"):
                self._old, self.socket, self._url = self.socket, None, url
                self._open()
                self._url = URL
        elif kind == "notification":
            sub = payload.get("subscription") or {}
            if str(sub.get("type") or "") in VOTE_KINDS:
                from sprigcast.chat import polls

                polls.POLLS.handle(str(sub.get("type")), payload.get("event") or {})
                return
            if str(sub.get("type") or "") in MODERATION_KINDS:
                from sprigcast.chat import twitch_mod

                twitch_mod.NEEDS.handle(str(sub.get("type")), payload.get("event") or {})
                return
            if sub.get("type") == "channel.raid" and "from_broadcaster_user_id" in (sub.get("condition") or {}):
                _raided_out(payload.get("event") or {})
                return
            event = from_twitch(str(sub.get("type") or ""), payload.get("event") or {}, str(meta.get("message_id") or ""))
            if event is not None:
                EVENTS.push(event)
        elif kind == "revocation":
            log.info("twitch events: Twitch stopped %s (%s)", (payload.get("subscription") or {}).get("type"),
                     (payload.get("subscription") or {}).get("status"))

    def _on_subscribed(self, missing: list, error: str, session: str = "") -> None:
        from sprigcast import events

        if session and session != self._session:
            return  # a link that dropped while it subscribed: its answer says nothing about the open one

        self.missing = list(missing)
        events.TWITCH_MISSING[0] = missing_words(missing) if missing and not error else ""
        if error == EXPIRED:  # closed here, opened again once Twitch is connected again (_open)
            self._say(f"offline: {EXPIRED}")
            socket, self.socket = self.socket, None
            self._close(socket)
            self._quiet.stop()
            log.info("twitch events: waiting until Twitch is connected again (the sign-in expired)")
            self._retry.start(EXPIRED_LOOK_S * 1000)
            return
        if error:
            self._say(f"offline: {error}")
            return
        self._tries = 0  # subscribed: a later drop starts the back-off over
        if missing:
            self._say(f"live (connect Twitch again once for {missing_words(missing)})")
        else:
            self._say("live")
