"""Twitch's own moderation powers, beyond timeout, ban and delete (chat/moderation.py):

* Warn: a real Twitch warning. The chatter can't chat again until they accept it.
* Held messages: lines Twitch's AutoMod holds for a moderator, to allow or deny.
* Unban requests: read the waiting ones and approve or deny them.
* Suspicious users: Twitch's ban evader detection and Shared Ban Info. Their lines are shown here, and an account
  can be marked monitored or restricted, or cleared.
* The mod log: actions done on Twitch itself (by you or your mods, on twitch.tv or another tool) go to
  chat/mod_log.py, beside SprigCast's own.
* Channels you moderate, so the Chat panel can open one.

The live parts come over the Twitch events link (chat/twitch_events.py), which already runs: no polling. NEEDS keeps
what waits on you (held lines, unban requests, suspicious users), for the Moderation page, the Chat panel's shield
and the phone. Calls to Twitch make web requests: run them on a worker. Nothing here writes names or lines to the log.
"""

from __future__ import annotations

import logging
import threading
import time
import urllib.parse
from dataclasses import asdict, dataclass, field

from sprigcast.core.heard import Heard
from sprigcast.output import twitch_auth

log = logging.getLogger(__name__)

WARN_SCOPE = "moderator:manage:warnings"
AUTOMOD_SCOPE = "moderator:manage:automod"
UNBAN_SCOPE = "moderator:manage:unban_requests"
SUSPICIOUS_READ_SCOPE = "moderator:read:suspicious_users"
SUSPICIOUS_SCOPE = "moderator:manage:suspicious_users"
MODERATED_SCOPE = "user:read:moderated_channels"
# channel.moderate v2 (the mod log) asks for all of these, read or manage; the manage ones SprigCast already asks for
# cover the rest (banned users, chat messages, chat settings, unban requests, warnings).
LOG_READ_SCOPES = ("moderator:read:blocked_terms", "moderator:read:moderators", "moderator:read:vips")
SCOPES = (WARN_SCOPE, AUTOMOD_SCOPE, UNBAN_SCOPE, SUSPICIOUS_READ_SCOPE, SUSPICIOUS_SCOPE, MODERATED_SCOPE,
          *LOG_READ_SCOPES)

WARN_MAX = 500  # Twitch's longest warning reason
UNBAN_TEXT_MAX = 500
SUSPICIOUS_STATUSES = ("ACTIVE_MONITORING", "RESTRICTED")
HELD_KEEP_S = 5 * 60  # Twitch lets a held line be allowed for about five minutes, then it expires
KEEP_LINES = 3  # a suspicious user's last few lines


@dataclass
class Held:
    """A line Twitch's AutoMod held for review."""
    id: str
    user_id: str
    user: str
    text: str
    why: str  # "automod" (with its category, like "swearing") or "blocked term"
    at: float = field(default_factory=time.time)


@dataclass
class UnbanRequest:
    id: str
    user_id: str
    user: str
    text: str
    at: float = field(default_factory=time.time)


@dataclass
class Suspicious:
    """An account Twitch marked: monitored (lines shown to mods) or restricted (lines only mods see)."""
    user_id: str
    user: str
    status: str  # "active_monitoring" or "restricted"
    why: list[str] = field(default_factory=list)  # "ban evader", "shared ban", "added by a mod"
    evader: str = ""  # Twitch's ban evasion guess: "possible", "likely" or ""
    shared_bans: int = 0  # how many other channels banned them (Shared Ban Info)
    lines: list[str] = field(default_factory=list)
    at: float = field(default_factory=time.time)


class NeedsYou:
    """What waits on you. Thread-safe; listeners get the kind that changed ("held", "unban", "suspicious",
    "warned") on whatever thread changed it, so a window hands it to its own thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.held: dict[str, Held] = {}
        self.unban: dict[str, UnbanRequest] = {}
        self.suspicious: dict[str, Suspicious] = {}
        self.warned: dict[str, str] = {}  # user id -> the reason, until they accept the warning
        self._listeners = Heard()  # a window's method is let go with its window

    def listen(self, fn) -> None:
        self._listeners.append(fn)

    def unlisten(self, fn) -> None:
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _changed(self, kind: str) -> None:
        for fn in list(self._listeners):
            try:
                fn(kind)
            except Exception:
                log.debug("needs-you listener failed", exc_info=True)

    def clear(self) -> None:
        with self._lock:
            self.held.clear()
            self.unban.clear()
            self.suspicious.clear()
            self.warned.clear()
        for kind in ("held", "unban", "suspicious", "warned"):
            self._changed(kind)

    def count(self) -> int:
        """How many things wait on you (for the shield's badge)."""
        self._expire()
        with self._lock:
            return len(self.held) + len(self.unban) + len(self.suspicious)

    def _expire(self) -> None:
        cut = time.time() - HELD_KEEP_S
        with self._lock:
            old = [k for k, h in self.held.items() if h.at < cut]
            for k in old:
                del self.held[k]
        if old:
            self._changed("held")

    def snapshot(self) -> dict:
        """{"held": [...], "unban": [...], "suspicious": [...], "warned": n}, oldest first, as plain dicts."""
        self._expire()
        with self._lock:
            return {"held": [asdict(h) for h in sorted(self.held.values(), key=lambda h: h.at)],
                    "unban": [asdict(u) for u in sorted(self.unban.values(), key=lambda u: u.at)],
                    "suspicious": [asdict(s) for s in sorted(self.suspicious.values(), key=lambda s: s.at)],
                    "warned": len(self.warned)}

    # From Twitch's live events -------------------------------------------------------------------------

    def handle(self, kind: str, event: dict) -> bool:
        """One EventSub notification. True when it was a moderation one (handled here)."""
        if kind == "automod.message.hold":
            mid = str(event.get("message_id") or "")
            if mid:
                with self._lock:
                    self.held[mid] = Held(mid, str(event.get("user_id") or ""), _name(event),
                                          _text(event.get("message")), _held_why(event))
                self._changed("held")
            return True
        if kind == "automod.message.update":
            with self._lock:
                gone = self.held.pop(str(event.get("message_id") or ""), None)
            if gone is not None:
                self._changed("held")
            return True
        if kind == "channel.unban_request.create":
            rid = str(event.get("id") or "")
            if rid:
                with self._lock:
                    self.unban[rid] = UnbanRequest(rid, str(event.get("user_id") or ""), _name(event),
                                                   str(event.get("text") or ""))
                self._changed("unban")
            return True
        if kind == "channel.unban_request.resolve":
            with self._lock:
                gone = self.unban.pop(str(event.get("id") or ""), None)
            if gone is not None:
                self._changed("unban")
            return True
        if kind == "channel.suspicious_user.message":
            self._suspicious_line(event)
            return True
        if kind == "channel.suspicious_user.update":
            uid = str(event.get("user_id") or "")
            status = str(event.get("low_trust_status") or "none")
            with self._lock:
                if status == "none":
                    changed = self.suspicious.pop(uid, None) is not None
                else:
                    found = self.suspicious.get(uid) or Suspicious(uid, _name(event), status, ["added by a mod"])
                    found.status = status
                    self.suspicious[uid] = found
                    changed = True
            if changed:
                self._changed("suspicious")
            return True
        if kind == "channel.warning.send":
            with self._lock:
                self.warned[str(event.get("user_id") or "")] = str(event.get("reason") or "")
            self._changed("warned")
            return True
        if kind == "channel.warning.acknowledge":
            with self._lock:
                gone = self.warned.pop(str(event.get("user_id") or ""), None)
            if gone is not None:
                self._changed("warned")
            return True
        if kind == "channel.moderate":
            to_mod_log(event)
            return True
        return False

    def _suspicious_line(self, event: dict) -> None:
        uid = str(event.get("user_id") or "")
        status = str(event.get("low_trust_status") or "none")
        if not uid or status == "none":
            return
        why = [w for t, w in (("ban_evader_detector", "ban evader"), ("shared_channel_ban", "shared ban"),
                              ("manually_added", "added by a mod")) if t in (event.get("types") or [])]
        evader = str(event.get("ban_evasion_evaluation") or "")
        with self._lock:
            found = self.suspicious.get(uid) or Suspicious(uid, _name(event), status)
            found.status, found.why = status, why or found.why
            found.evader = evader if evader in ("possible", "likely") else ""
            found.shared_bans = len(event.get("shared_ban_channel_ids") or [])
            text = _text(event.get("message"))
            if text:
                found.lines = (found.lines + [text])[-KEEP_LINES:]
            found.at = time.time()
            self.suspicious[uid] = found
        self._changed("suspicious")

    def drop(self, kind: str, key: str) -> None:
        """Take one off the list after acting on it here (Twitch's own event follows, and finds it gone)."""
        with self._lock:
            gone = getattr(self, kind, {}).pop(key, None)
        if gone is not None:
            self._changed(kind)


NEEDS = NeedsYou()


def _name(event: dict) -> str:
    return str(event.get("user_name") or event.get("user_login") or "")


def _text(message) -> str:
    if isinstance(message, dict):
        return str(message.get("text") or "")
    return str(message or "")


def _held_why(event: dict) -> str:
    if event.get("reason") == "blocked_term":
        return "blocked term"
    category = str((event.get("automod") or {}).get("category") or "").replace("_", " ")
    return f"automod: {category}" if category else "automod"


# The mod log ----------------------------------------------------------------------------------------------

# channel.moderate v2 actions -> (mod_log action, the event key holding who it was done to)
LOG_ACTIONS = {
    "ban": ("ban", "ban"), "unban": ("unban", "unban"), "timeout": ("timeout", "timeout"),
    "untimeout": ("untimeout", "untimeout"), "delete": ("delete", "delete"), "warn": ("warn", "warn"),
    "clear": ("clear", ""), "slow": ("slow", ""), "slowoff": ("slow off", ""), "followers": ("followers only", ""),
    "followersoff": ("followers only off", ""), "subscribers": ("subscribers only", ""),
    "subscribersoff": ("subscribers only off", ""), "emoteonly": ("emote only", ""),
    "emoteonlyoff": ("emote only off", ""), "uniquechat": ("unique chat", ""), "uniquechatoff": ("unique chat off", ""),
    "approve_unban_request": ("unban request approved", "unban_request"),
    "deny_unban_request": ("unban request denied", "unban_request"),
}


def to_mod_log(event: dict) -> None:
    """A moderation action done on Twitch (by you or a mod, anywhere) -> one line in SprigCast's mod log.
    mod_log drops the repeat of an action SprigCast made itself and Twitch then reports."""
    what = LOG_ACTIONS.get(str(event.get("action") or ""))
    if what is None:
        return
    try:
        from sprigcast.chat import mod_log
    except ImportError:  # the log isn't built yet
        return
    action, key = what
    target = event.get(key) or {} if key else {}
    mod_id = str(event.get("moderator_user_id") or "")
    yours = mod_id and mod_id == str(event.get("broadcaster_user_id") or "")
    seconds = 0
    if action == "timeout":
        seconds = _seconds_until(str(target.get("expires_at") or ""))
    try:
        mod_log.note(action, "twitch", by="you" if yours else "mod",
                     mod="" if yours else str(event.get("moderator_user_name") or event.get("moderator_user_login") or ""),
                     user=str(target.get("user_name") or target.get("user_login") or ""),
                     why=str(target.get("reason") or target.get("moderator_message") or ""), seconds=seconds)
    except Exception:
        log.debug("mod log note failed", exc_info=True)


def _seconds_until(stamp: str) -> int:
    from datetime import datetime

    try:
        return max(0, int(datetime.fromisoformat(stamp).timestamp() - time.time()))
    except ValueError:
        return 0


# Calls (worker) ---------------------------------------------------------------------------------------------


def _moderate(channel: str, scope: str, call):
    try:
        return twitch_auth._as_moderator(channel, scope, call)
    except twitch_auth.NeedsReconnect as exc:
        from sprigcast.chat.moderation import NeedsAllow

        raise NeedsAllow("twitch", "Connect Twitch again once to allow this (Settings › Going Live › Destinations).") \
            from exc
    except twitch_auth.TwitchAuthError as exc:
        from sprigcast.chat.moderation import ModerationError

        raise ModerationError(str(exc)) from exc


def warn(channel: str, user_id: str, reason: str) -> None:
    """Send `user_id` a Twitch warning in `channel` (yours, or one you moderate). They must accept it before they
    can chat again. Raises moderation.ModerationError (NeedsAllow before the sign-in allows it)."""
    reason = " ".join(str(reason or "").split())[:WARN_MAX] or "Please follow the chat rules."

    def call(token, where, cid):
        twitch_auth._send("POST", f"/moderation/warnings?{where}", {"data": {"user_id": str(user_id), "reason": reason}},
                          token, cid)

    _moderate(channel, WARN_SCOPE, call)
    log.info("twitch chat: warn done")  # in the logbook, no names


def held_answer(message_id: str, allow: bool) -> None:
    """Allow or deny a line AutoMod held in your own chat. Raises moderation.ModerationError."""
    from sprigcast.chat.moderation import ModerationError, NeedsAllow

    body = {"user_id": "", "msg_id": str(message_id), "action": "ALLOW" if allow else "DENY"}
    try:
        twitch_auth.helix_send("POST", lambda uid: "/moderation/automod/message", body, scope=AUTOMOD_SCOPE,
                               fill_id="user_id")
    except twitch_auth.MissingScope as exc:
        raise NeedsAllow("twitch", str(exc)) from exc
    except twitch_auth.NotFound as exc:  # expired, or another mod got there first
        NEEDS.drop("held", str(message_id))
        raise ModerationError("That line isn't held any more.") from exc
    except twitch_auth.TwitchAuthError as exc:
        raise ModerationError(str(exc)) from exc
    NEEDS.drop("held", str(message_id))
    log.info("twitch chat: held line %s", "allowed" if allow else "denied")


def unban_requests(channel: str = "") -> list[dict]:
    """The waiting unban requests in `channel` (default yours); also puts them on NEEDS when it's yours."""
    found: list[dict] = []

    def call(token, where, cid):
        cursor = ""
        for _ in range(10):  # 100 a page
            page = f"/moderation/unban_requests?{where}&status=pending&first=100"
            if cursor:
                page += f"&after={urllib.parse.quote(cursor)}"
            reply = twitch_auth._send("GET", page, None, token, cid)
            found.extend(reply.get("data") or [])
            cursor = str((reply.get("pagination") or {}).get("cursor") or "")
            if not cursor:
                break

    own = str((twitch_auth._load() or {}).get("login") or "")
    _moderate(channel or own, UNBAN_SCOPE, call)
    rows = [{"id": str(r.get("id") or ""), "user_id": str(r.get("user_id") or ""),
             "user": str(r.get("user_name") or r.get("user_login") or ""), "text": str(r.get("text") or ""),
             "at": _stamp(str(r.get("created_at") or ""))} for r in found]
    if not channel or channel.lower().lstrip("#") == own.lower():
        with NEEDS._lock:
            NEEDS.unban = {r["id"]: UnbanRequest(**r) for r in rows if r["id"]}
        NEEDS._changed("unban")
    return rows


def unban_answer(request_id: str, approve: bool, text: str = "", channel: str = "") -> None:
    """Approve (unbans them) or deny an unban request, with an optional note they see."""
    query = f"&unban_request_id={urllib.parse.quote(str(request_id))}&status={'approved' if approve else 'denied'}"
    note = " ".join(str(text or "").split())[:UNBAN_TEXT_MAX]
    if note:
        query += f"&resolution_text={urllib.parse.quote(note)}"

    def call(token, where, cid):
        twitch_auth._send("PATCH", f"/moderation/unban_requests?{where}{query}", None, token, cid)

    _moderate(channel or str((twitch_auth._load() or {}).get("login") or ""), UNBAN_SCOPE, call)
    NEEDS.drop("unban", str(request_id))
    log.info("twitch chat: unban request %s", "approved" if approve else "denied")


def mark_suspicious(user_id: str, status: str, channel: str = "") -> None:
    """status "ACTIVE_MONITORING" or "RESTRICTED"; "" clears it (Twitch: no treatment)."""
    if status and status not in SUSPICIOUS_STATUSES:
        raise ValueError(f"status must be one of {SUSPICIOUS_STATUSES} or empty")

    def call(token, where, cid):
        if status:
            twitch_auth._send("POST", f"/moderation/suspicious_users?{where}",
                              {"user_id": str(user_id), "status": status}, token, cid)
        else:
            twitch_auth._send("DELETE", f"/moderation/suspicious_users?{where}&user_id={urllib.parse.quote(str(user_id))}",
                              None, token, cid)

    _moderate(channel or str((twitch_auth._load() or {}).get("login") or ""), SUSPICIOUS_SCOPE, call)
    if not status:
        NEEDS.drop("suspicious", str(user_id))
    log.info("twitch chat: suspicious status %s", status.lower() or "cleared")


def moderated_channels() -> list[dict]:
    """The channels your Twitch account moderates (not your own): [{"id", "login", "name"}], by name."""
    rows: list[dict] = []
    cursor = ""
    try:
        for _ in range(10):
            path = "/moderation/channels?user_id={uid}&first=100" + (f"&after={urllib.parse.quote(cursor)}" if cursor else "")
            reply = twitch_auth.helix_get(lambda uid, p=path: p.replace("{uid}", uid), scope=MODERATED_SCOPE)
            rows += reply.get("data") or []
            cursor = str((reply.get("pagination") or {}).get("cursor") or "")
            if not cursor:
                break
    except twitch_auth.MissingScope as exc:
        from sprigcast.chat.moderation import NeedsAllow

        raise NeedsAllow("twitch", str(exc)) from exc
    out = [{"id": str(r.get("broadcaster_id") or ""), "login": str(r.get("broadcaster_login") or ""),
            "name": str(r.get("broadcaster_name") or r.get("broadcaster_login") or "")} for r in rows]
    return sorted(out, key=lambda r: r["name"].lower())


def _stamp(text: str) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return time.time()


def on_link_up(scopes: set[str]) -> None:
    """The events link subscribed (helper thread): load the unban requests that came in while SprigCast was shut."""
    if UNBAN_SCOPE not in scopes and "moderator:read:unban_requests" not in scopes:
        return
    try:
        unban_requests()
    except Exception as exc:  # noqa: BLE001 (no network, not allowed...)
        log.info("twitch chat: unban requests not read (%s)", exc)
