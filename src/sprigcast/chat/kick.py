"""Read a Kick channel's chat from just its name, through Kick's official developer API.

Kick's official API sends chat only to a web server, by webhook, which a desktop app can't receive. So
SprigCast's own small relay (integrations/kick-chat, at kickchat.slothbloom.com) takes Kick's signed
webhooks and passes each channel's chat down one WebSocket to whoever is reading it. Nobody signs in: the
relay subscribes with SprigCast's own Kick app. SprigCast never talks to kick.com itself (it sits behind
Cloudflare, which turned the old unofficial reader away), only to the relay.

Light and safe, like the other readers:
* it runs only while the hub wants Kick chat (the Chat panel on screen, or a chat source in a bloom);
* one WebSocket on Qt's event loop, no thread; a "ping" every few minutes keeps the link honest;
* a failure is a quiet status ("offline: <why>") and a slow retry, never a dialog, and never near the stream.

Relay messages (JSON text frames): {"type": "ready", "user_id", "slug"}, {"type": "error", "why"},
{"type": "event", "event": "<Kick event type>", "id": "<Kick's message id>", "data": {<Kick's webhook payload>}},
and "pong". Follows, subs, gifted subs and Kicks also go out as stream events (alerts).
"""

from __future__ import annotations

import json
import logging
import os
import re

from PySide6.QtCore import QObject, QSettings, QTimer, QUrl, Signal

from sprigcast.chat import ChatMessage

log = logging.getLogger(__name__)

RELAY = "wss://kickchat.slothbloom.com/v1/chat"
RELAY_SETTING = "kick/chat_relay"  # another relay (testing); SPRIGCAST_KICK_CHAT_URL overrides both
EMOTE_URL = "https://files.kick.com/emotes/{id}/fullsize"
BACKOFF = (5, 15, 30, 60, 120, 300)  # seconds between tries after a drop
QUICK_RETRY = 1  # the first try back after a working link drops
NOT_FOUND_RETRY = 300  # a name Kick doesn't know: look again now and then (it may be a typo being fixed)
PING_EVERY = 4 * 60 * 1000
REDEEMS_EVERY = 3000  # ms between looks for waiting Kick redemptions (only while a plugin has a Kick reward)
QUIET_LIMIT = 9 * 60 * 1000  # nothing at all (not even a pong) for this long: the link is dead
CONNECT_LIMIT = 30 * 1000  # a link not open by then is tried again (a stuck handshake has no time limit of its own)
_EMOTE = re.compile(r"\[emote:(\d+):([^\]]*)\]")
_SLUG = re.compile(r"^[A-Za-z0-9_-]{2,30}$")


def slug_from_text(text: str) -> str | None:
    """'kick.com/name', 'name' or '@name' -> 'name'."""
    text = text.strip()
    m = re.match(r"^(?:https?://)?(?:www\.)?kick\.com/(?:popout/)?([A-Za-z0-9_-]{2,30})(?:[/?#].*)?$", text, re.I)
    if m:
        return m.group(1).lower()
    text = text.lstrip("@")
    return text.lower() if _SLUG.match(text) else None


def relay_url(slug: str) -> str:
    base = os.environ.get("SPRIGCAST_KICK_CHAT_URL") or str(QSettings().value(RELAY_SETTING, "") or "") or RELAY
    return f"{base}?channel={slug}"  # slugs are only letters, digits, - and _


def _content(text: str) -> tuple[str, list, dict]:
    """'hi [emote:37226:KEKW]' -> ('hi KEKW', [(3, 6, 'kick-37226')], {'kick-37226': url})."""
    out, emotes, images, at = "", [], {}, 0
    for m in _EMOTE.finditer(text):
        out += text[at:m.start()]
        name = m.group(2) or "emote"
        key = f"kick-{m.group(1)}"
        emotes.append((len(out), len(out) + len(name) - 1, key))
        images[key] = EMOTE_URL.format(id=m.group(1))
        out += name
        at = m.end()
    return out + text[at:], emotes, images


def _name(person) -> str:
    return str((person or {}).get("username") or "someone") if isinstance(person, dict) else "someone"


def message_from_event(event: str, data: dict) -> ChatMessage | None:
    """One Kick webhook (its type and payload) -> a ChatMessage, or None for ones SprigCast doesn't show."""
    if event == "chat.message.sent":
        sender = data.get("sender") or {}
        identity = sender.get("identity") or {}
        text, emotes, images = _content(str(data.get("content", "")))
        badges = tuple(str(b.get("type", "")) for b in identity.get("badges") or [] if isinstance(b, dict) and b.get("type"))
        colour = str(identity.get("username_color") or "")
        return ChatMessage(platform="kick", user=_name(sender), text=text,
                           color=colour if re.fullmatch(r"#[0-9A-Fa-f]{6}", colour) else "",
                           id=str(data.get("message_id", "")), user_id=str(sender.get("user_id", "")),
                           badges=badges, emotes=emotes, images=images,
                           picture=str(sender.get("profile_picture") or ""))
    if event == "channel.subscription.new":
        text = f"{_name(data.get('subscriber'))} subscribed"
    elif event == "channel.subscription.renewal":
        months = data.get("duration")
        text = f"{_name(data.get('subscriber'))} subscribed" + (f" for {months} months" if months else " again")
    elif event == "channel.followed":
        follower = data.get("follower") or {}
        return ChatMessage(platform="kick", user="", text=f"{_name(follower)} followed", notice=True, kind="Follow", count=1,
                           user_id=str(follower.get("user_id", "")) if isinstance(follower, dict) else "")
    elif event == "kicks.gifted":
        gift = data.get("gift") if isinstance(data.get("gift"), dict) else {}
        text = f"{_name(data.get('sender'))} sent {int(gift.get('amount') or 0):,} Kicks"
        if gift.get("message"):
            text += f": {gift['message']}"
    elif event == "channel.subscription.gifts":
        gifted = data.get("giftees") or []
        who = "Someone" if (data.get("gifter") or {}).get("is_anonymous") else _name(data.get("gifter"))
        text = f"{who} gifted {len(gifted)} sub{'s' if len(gifted) != 1 else ''}"
    else:
        return None
    if event == "kicks.gifted":
        return ChatMessage(platform="kick", user="", text=text, notice=True, kind="Kicks", count=0)
    gifts = event == "channel.subscription.gifts"
    return ChatMessage(platform="kick", user="", text=text, notice=True, kind="Gift Subs" if gifts else "Sub",
                       count=len(data.get("giftees") or []) if gifts else 1)


_WHO = {"channel.followed": "follower", "channel.subscription.new": "subscriber",
        "channel.subscription.renewal": "subscriber", "channel.subscription.gifts": "gifter", "kicks.gifted": "sender"}


def event_from_kick(event: str, data: dict, event_id: str = ""):
    """event_from_kick_words, with the viewer's profile picture when Kick sent one (alert cards show it)."""
    import dataclasses

    made = event_from_kick_words(event, data, event_id)
    person = data.get(_WHO.get(event, ""))
    picture = str(person.get("profile_picture") or "") if isinstance(person, dict) and not person.get(
        "is_anonymous") else ""
    return dataclasses.replace(made, picture=picture) if made is not None and picture else made


def event_from_kick_words(event: str, data: dict, event_id: str = ""):
    """A Kick webhook that is a stream event (a follow, a sub, a renewal, gifted subs, Kicks) -> StreamEvent for
    alerts; None for the rest. event_id: Kick's message id, so the same webhook twice shows once."""
    from sprigcast.events import StreamEvent

    def who(person) -> tuple[str, str]:
        if not isinstance(person, dict) or person.get("is_anonymous"):
            return "", ""
        return str(person.get("username") or ""), str(person.get("user_id") or "")

    common = {"platform": "kick", "id": f"kick-{event_id}" if event_id else ""}
    if event == "channel.followed":
        user, uid = who(data.get("follower"))
        return StreamEvent(kind="follow", user=user, user_id=uid, **common) if user else None
    if event == "channel.subscription.new":
        user, uid = who(data.get("subscriber"))
        return StreamEvent(kind="sub", user=user, user_id=uid, tier="1", **common)
    if event == "channel.subscription.renewal":
        user, uid = who(data.get("subscriber"))
        months = int(data.get("duration") or 0)
        return StreamEvent(kind="resub", user=user, user_id=uid, tier="1", amount=max(1, months), **common)
    if event == "channel.subscription.gifts":
        user, uid = who(data.get("gifter"))
        count = len(data.get("giftees") or [])
        return StreamEvent(kind="gift", user=user, user_id=uid, tier="1", amount=max(1, count), **common)
    if event == "channel.reward.redemption.updated":
        return redeem_from_kick(data) if str(data.get("status") or "") == "pending" else None
    if event == "kicks.gifted":
        user, uid = who(data.get("sender"))
        gift = data.get("gift") if isinstance(data.get("gift"), dict) else {}
        amount = int(gift.get("amount") or 0)
        if amount <= 0:
            return None
        return StreamEvent(kind="cheer", user=user, user_id=uid, amount=amount, money=f"{amount:,} Kicks",
                           text=str(gift.get("message") or ""), reward=str(gift.get("name") or ""), **common)
    return None


def redeem_from_kick(row: dict):
    """A Kick redemption (webhook payload or a row of the pending list) -> StreamEvent(kind="redeem"), or None.
    Its id is the redemption's, so the same one heard twice (webhook and list) goes out once."""
    from sprigcast.events import StreamEvent

    rid = str(row.get("id") or "")
    reward = row.get("reward") if isinstance(row.get("reward"), dict) else {}
    redeemer = row.get("redeemer") if isinstance(row.get("redeemer"), dict) else {}
    if not rid or not reward.get("id"):
        return None
    return StreamEvent(kind="redeem", platform="kick", user=str(redeemer.get("username") or ""),
                       user_id=str(redeemer.get("user_id") or ""), amount=int(reward.get("cost") or 0),
                       text=str(row.get("user_input") or ""), reward=str(reward.get("title") or ""),
                       reward_id=str(reward["id"]), id=f"kick-redeem-{rid}", ref=rid)


class KickChat(QObject):
    message = Signal(object)
    deleted = Signal(str)
    cleared = Signal(str)  # a banned or timed-out user id
    status = Signal(str)
    _pending = Signal(object)  # waiting redemptions read on a worker, handed back to the UI thread
    platform = "kick"

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.channel = ""
        self.room = ""  # the channel's Kick id, once the relay has said it
        self.socket = None
        self._wanted = False
        self._tries = 0
        self._why = ""  # the last failure logged, so a long outage is one log line, not one a try
        self._wait_after_close = 0  # set by the relay's error: how long to wait before trying again
        self._seen: list[str] = []
        self._others: set[str] | None = None  # waiting redemptions of rewards no plugin runs, at the last look
        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.timeout.connect(self._open)
        self._ping = QTimer(self)
        self._ping.setInterval(PING_EVERY)
        self._ping.timeout.connect(self._send_ping)
        self._quiet = QTimer(self)
        self._quiet.setSingleShot(True)
        self._quiet.setInterval(QUIET_LIMIT)
        self._quiet.timeout.connect(lambda: self._failed("no word from the Kick chat relay"))
        self._connecting = QTimer(self)
        self._connecting.setSingleShot(True)
        self._connecting.setInterval(CONNECT_LIMIT)
        self._connecting.timeout.connect(lambda: self._failed("Kick chat isn't reachable right now"))
        # Kick redemptions of SprigCast's own rewards: looked for every few seconds, only while a plugin has a Kick
        # reward and this chat is being read (one small call; nothing at all otherwise)
        self._redeems = QTimer(self)
        self._redeems.setInterval(REDEEMS_EVERY)
        self._redeems.timeout.connect(self._look_for_redeems)
        self._pending.connect(self._got_redeems)
        self._looking = False
        self._heard: list[str] = []  # redemptions already passed on (one left pending is listed again and again)

    def start(self, slug: str) -> None:
        if self._wanted and slug == self.channel:
            return
        self.stop()
        self.channel, self._wanted, self._tries, self._why, self.room = slug, True, 0, "", ""
        self._redeems.start()
        self._open()

    def stop(self) -> None:
        self._wanted = False
        self._redeems.stop()
        self._retry.stop()
        self._close()

    def _close(self) -> None:
        self._ping.stop()
        self._quiet.stop()
        self._connecting.stop()
        if self.socket is not None:
            socket, self.socket = self.socket, None
            for signal in (socket.connected, socket.disconnected, socket.textMessageReceived):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
            socket.abort()
            socket.deleteLater()

    def _open(self) -> None:
        from PySide6.QtWebSockets import QWebSocket

        if not self._wanted:
            return
        self.status.emit("connecting")
        self._wait_after_close = 0
        self.socket = QWebSocket()
        self.socket.connected.connect(self._connected)
        self.socket.disconnected.connect(self._disconnected)
        self.socket.textMessageReceived.connect(self.handle_text)
        self.socket.open(QUrl(relay_url(self.channel)))
        self._connecting.start()

    def _connected(self) -> None:
        self._connecting.stop()
        self._ping.start()
        self._quiet.start()

    def _disconnected(self) -> None:
        # never connected (no network, relay down) or dropped later. A drop after reading fine is usually the
        # relay being moved or updated by Cloudflare (code 1001/1006, overnight soak 2026-11-19): the close code
        # goes in the log, and the first try back is quick so little chat is missed.
        was_reading = self._quiet.isActive()
        why = "Kick chat isn't reachable right now"
        if was_reading:
            raw = self.socket.closeCode() if self.socket is not None else 0
            code = int(getattr(raw, "value", raw) or 0)
            reason = self.socket.closeReason() if self.socket is not None else ""
            why = f"disconnected (code {code}{': ' + reason if reason else ''})" if code else "disconnected"
        wait = self._wait_after_close or (QUICK_RETRY if was_reading and self._tries == 0 else 0)
        self._failed(why, wait)

    def _send_ping(self) -> None:
        if self.socket is not None:
            self.socket.sendTextMessage("ping")

    def handle_text(self, payload: str) -> None:
        self._quiet.start()
        if payload == "pong":
            return
        try:
            frame = json.loads(payload)
        except ValueError:
            return
        if not isinstance(frame, dict):
            return
        kind = frame.get("type")
        if kind == "ready":
            self._tries, self._why = 0, ""
            self.room = str(frame.get("user_id") or "")  # the channel's id: its 7TV emotes
            self.status.emit("live")
        elif kind == "error":
            why = str(frame.get("why") or "Kick chat isn't available")[:120]
            self._wait_after_close = NOT_FOUND_RETRY if "no kick channel" in why.lower() else 0
            self._failed(why, self._wait_after_close)
        elif kind == "event":
            data = frame.get("data") if isinstance(frame.get("data"), dict) else {}
            event = str(frame.get("event") or "")
            if event == "moderation.banned":
                user_id = (data.get("banned_user") or {}).get("user_id")
                if user_id:
                    self.cleared.emit(str(user_id))
                return
            stream_event = event_from_kick(event, data, str(frame.get("id") or ""))
            if stream_event is not None:
                from sprigcast.events import EVENTS

                EVENTS.push(stream_event)
            message = message_from_event(event, data)
            if message is None:
                return
            if message.id:
                if message.id in self._seen:
                    return
                self._seen = (self._seen + [message.id])[-300:]
            self.message.emit(message)

    def _look_for_redeems(self) -> None:
        from sprigcast import community

        if self._looking or not (community.kick_reward_ids() or community.hears_all_kick()):
            self._others = None
            return
        self._looking = True

        def read():
            from sprigcast import rewards

            try:
                rows = rewards.kick_pending()
            except Exception as exc:  # noqa: BLE001 (signed out, Kick busy: try again next time)
                log.debug("kick redemptions: not read (%s)", exc)
                rows = None
            self._pending.emit(rows)

        from sprigcast.core import workers

        workers.run(read, name="kick-redeems")

    def _got_redeems(self, rows) -> None:
        from sprigcast import community
        from sprigcast.events import EVENTS

        self._looking = False
        if rows is None:
            return
        ours = community.kick_reward_ids()
        others, before = set(), self._others
        for row in rows:
            event = redeem_from_kick(row) if isinstance(row, dict) else None
            if event is None:
                continue
            if event.reward_id in ours:
                if event.ref not in self._heard:
                    self._heard = (self._heard + [event.ref])[-500:]
                    EVENTS.push(event)
                continue
            # a reward no plugin runs stays waiting until the streamer accepts it on Kick, so only ones that weren't
            # there at the last look are new (at the first look, none)
            others.add(event.ref)
            if community.hears_all_kick() and before is not None and event.ref not in before:
                EVENTS.push(event)
        self._others = others

    def _failed(self, why: str, wait: int = 0) -> None:
        self._close()
        if not self._wanted or self._retry.isActive():
            return
        if not wait:
            wait = BACKOFF[min(self._tries, len(BACKOFF) - 1)]
            self._tries += 1
        if why != self._why:
            log.info("kick chat: %s; trying again in %d s", why, wait)  # no names
            self._why = why
        self.status.emit(f"offline: {why}")
        self._retry.start(wait * 1000)
