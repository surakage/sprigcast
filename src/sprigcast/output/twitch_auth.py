"""Connect a Twitch account so SprigCast fetches the stream key itself (no copy-pasting).

Uses Twitch's Device Code Grant Flow, the sign-in made for apps without a web server:
SprigCast shows a short code, you approve it at twitch.tv/activate, and Twitch hands back
tokens. Only `channel:read:stream_key`, `user:write:chat` (send chat from the Chat panel) and
`channel:manage:broadcast` (Stream details: title, category, tags) are requested, plus chat moderation and, for
store plugins, `channel:read:ads` (Ad break countdown) and `channel:manage:clips` (Random Clip Player: your own
clips' video files). Tokens live in the OS credential
store (like stream keys), never in scenes.json.

Twitch needs a registered app's Client ID. A Public client has no secret, so the ID can be
shipped in open-source code; it can also be overridden in QSettings ("twitch/client_id").
"""

from __future__ import annotations

import json
import logging
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from sprigcast.output.keys import get_key, set_key

log = logging.getLogger(__name__)

DEFAULT_CLIENT_ID = "jsv3nwvolg6ph5e5s9tyzphwzcyvbp"  # SprigCast's public Twitch app (Public client: no secret)
# Your stream key, sending chat from the Chat panel, and changing your title, category and tags (Stream details)
CHAT_SCOPE = "user:write:chat"
# Chat moderation from the Chat panel: timeout and ban, delete a message, block an account.
MOD_SCOPES = ("moderator:manage:banned_users", "moderator:manage:chat_messages", "user:manage:blocked_users")
# Store plugins: the Ad break countdown reads when ads come; the Random Clip Player fetches your own clips' videos.
ADS_SCOPE = "channel:read:ads"
SNOOZE_SCOPE = "channel:manage:ads"  # (user 2026-12-23 "yes on snooze") Ad Break Countdown's Snooze Next Ad
CLIPS_SCOPE = "channel:manage:clips"
# Break & End Guard: runs an ad on a break and at the end, and raids before going offline.
COMMERCIAL_SCOPE = "channel:edit:commercial"
RAIDS_SCOPE = "channel:manage:raids"
FOLLOWS_SCOPE = "user:read:follows"  # the raid search looks at live channels you follow
REWARDS_SCOPE = "channel:manage:redemptions"  # viewers suggest raids with a channel point reward SprigCast makes
# The Chat panel's mod bar: slow, followers-only, subscribers-only and emote-only modes, and Shield Mode.
SETTINGS_SCOPE = "moderator:manage:chat_settings"
SHIELD_SCOPE = "moderator:manage:shield_mode"
SHOUTOUT_SCOPE = "moderator:manage:shoutouts"  # the Chat Bot's !so (chat_actions.py)
FOLLOWERS_SCOPE = "moderator:read:followers"  # new follows on the Activity tab (chat/follows.py)
# Stream events for plugins (alerts, the Emote wall's showers): follows, subs and gifts, and cheers.
EVENT_SCOPES = ("moderator:read:followers", "channel:read:subscriptions", "bits:read")
MODS_SCOPE = "moderation:read"  # Fan Crown's "Moderators may take it" (off): who your moderators are
# Slash commands typed in the Chat panel (chat/slash.py): /announce, /mod and /unmod, /vip and /unvip
ANNOUNCE_SCOPE = "moderator:manage:announcements"
MODERATORS_SCOPE = "channel:manage:moderators"
VIPS_SCOPE = "channel:manage:vips"
HYPE_SCOPE = "channel:read:hype_train"  # a Sprout's Hype Train trigger (sprouts.py)
# (Rosemary 12-30) Chat Walkers' Everyone in Chat: who is in your chat, lurkers too (walker_lurkers.py)
CHATTERS_SCOPE = "moderator:read:chatters"
# Twitch's own moderation (chat/twitch_mod.py): Warn, held AutoMod lines, unban requests, ban evaders and Shared Ban
# Info, the mod log of actions done on Twitch, and the channels you moderate.
TWITCH_MOD_SCOPES = ("moderator:manage:warnings", "moderator:manage:automod", "moderator:manage:unban_requests",
                     "moderator:read:suspicious_users", "moderator:manage:suspicious_users",
                     "user:read:moderated_channels", "moderator:read:blocked_terms", "moderator:read:moderators",
                     "moderator:read:vips")
# One poll everywhere and Twitch predictions (chat/polls.py); Auto Mod's words kept in step with Twitch's blocked
# terms (chat/blocked_terms.py).
CHAT_TOOL_SCOPES = ("channel:manage:polls", "channel:manage:predictions", "moderator:manage:blocked_terms")
SCOPES = ("channel:read:stream_key user:write:chat channel:manage:broadcast " + " ".join(MOD_SCOPES)
          + f" {ADS_SCOPE} {CLIPS_SCOPE} {SETTINGS_SCOPE} {SHIELD_SCOPE} {COMMERCIAL_SCOPE} {RAIDS_SCOPE}"
          + f" {FOLLOWS_SCOPE} {REWARDS_SCOPE} {MODS_SCOPE} {SHOUTOUT_SCOPE} " + " ".join(EVENT_SCOPES)
          + f" {ANNOUNCE_SCOPE} {MODERATORS_SCOPE} {VIPS_SCOPE} {HYPE_SCOPE} {SNOOZE_SCOPE} {CHATTERS_SCOPE} "
          + " ".join(TWITCH_MOD_SCOPES) + " " + " ".join(CHAT_TOOL_SCOPES))
TOKEN_REF = "twitch/oauth"  # keyring entry holding {"access_token", "refresh_token", "expires_at", "login", "user_id"}
DEVICE_URL = "https://id.twitch.tv/oauth2/device"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"
HELIX = "https://api.twitch.tv/helix"
TIMEOUT = 10
# Twitch hands public apps (no client secret) a refresh token that works once. Two refreshes at the same
# moment (going live while a chat message goes out) would spend it twice and sign you out: one at a time.
_refresh_lock = threading.Lock()


class TwitchAuthError(Exception):
    """Something the user has to act on, worded for them."""


class NotSaved(TwitchAuthError):
    """Twitch said yes but the password store refused to keep the sign-in. str(): for the streamer; detail: the
    technical words (for Send Report)."""

    def __init__(self, detail: str):
        super().__init__("Twitch said yes, but this computer wouldn't keep the sign-in. Try again, or send a report.")
        self.detail = detail


class NotFound(TwitchAuthError):
    """Twitch has no such thing (404): a reward deleted on Twitch, say. Trying again won't help."""


class Pending(Exception):
    """The user hasn't approved the code yet (or we were asked to slow down)."""


def client_id() -> str:
    try:
        from PySide6.QtCore import QSettings

        override = str(QSettings().value("twitch/client_id", "") or "").strip()
    except Exception:
        override = ""
    return override or DEFAULT_CLIENT_ID


def _post(url: str, fields: dict) -> dict:
    data = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read() or b"{}"
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read() or b"{}")
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        body.setdefault("status", exc.code)
        return {"error": body}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TwitchAuthError(f"Couldn't reach Twitch: {exc}") from exc
    try:
        return json.loads(raw)
    except ValueError as exc:  # a web page instead of Twitch's answer (a Wi-Fi sign-in page in the way)
        raise TwitchAuthError("Couldn't reach Twitch: the answer wasn't Twitch's") from exc


def _get(path: str, token: str, cid: str) -> dict:
    request = urllib.request.Request(
        f"{HELIX}{path}", headers={"Authorization": f"Bearer {token}", "Client-Id": cid}
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise PermissionError("token rejected") from exc
        raise TwitchAuthError(f"Twitch said {exc.code} for {path.split('?')[0]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TwitchAuthError(f"Couldn't reach Twitch: {exc}") from exc


# Device sign-in -----------------------------------------------------------------------


@dataclass
class DeviceCode:
    device_code: str
    user_code: str
    verification_uri: str
    interval: int
    expires_at: float


def _with_code(uri: str, user_code: str) -> str:
    """Twitch's activate page with the code filled in (device-code=...), so approving is two clicks with nothing typed.
    Twitch's answer already carries it; added here if it ever doesn't."""
    if "device-code=" in uri or not user_code:
        return uri
    return f"{uri}{'&' if '?' in uri else '?'}device-code={urllib.parse.quote(user_code)}"


def start_device_flow(cid: str | None = None) -> DeviceCode:
    cid = cid or client_id()
    if not cid:
        raise TwitchAuthError("SprigCast has no Twitch Client ID yet (Settings › Going Live › Destinations).")
    reply = _post(DEVICE_URL, {"client_id": cid, "scopes": SCOPES})
    if "error" in reply:
        raise TwitchAuthError(f"Twitch refused to start sign-in: {reply['error'].get('message', reply['error'])}")
    return DeviceCode(
        device_code=reply["device_code"],
        user_code=reply["user_code"],
        verification_uri=_with_code(reply["verification_uri"], reply["user_code"]),
        interval=int(reply.get("interval", 5)),
        expires_at=time.time() + int(reply.get("expires_in", 1800)),
    )


def poll_device_flow(code: DeviceCode, cid: str | None = None) -> dict:
    """One check: returns the saved account once approved, raises Pending while waiting."""
    cid = cid or client_id()
    if time.time() > code.expires_at:
        raise TwitchAuthError("The code expired. Click Connect again.")
    reply = _post(
        TOKEN_URL,
        {
            "client_id": cid,
            "scopes": SCOPES,
            "device_code": code.device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        },
    )
    if "error" in reply:
        message = str(reply["error"].get("message", ""))
        if message in ("authorization_pending", "slow_down"):
            raise Pending(message)
        if message == "access_denied":
            raise TwitchAuthError("Sign-in was declined on Twitch.")
        raise TwitchAuthError(f"Twitch sign-in failed: {message or reply['error']}")
    return _save_tokens(reply, cid)


# Sign-in in the browser, no code (user 2026-12-29 13:30Z: "go straight to authorize, to save a step") ---------------
# Twitch's PKCE flow for Public apps: the browser opens Twitch's Authorize page (no page at all for someone who already
# approved these permissions) and comes back to SprigCast on localhost. Twitch matches the redirect exactly, so the
# port is fixed and BROWSER_REDIRECT is registered under OAuth Redirect URLs on SprigCast's Twitch app. The device
# flow above stays for Use a Code (another device, a browser that didn't open) and the phone.
AUTH_URL = "https://id.twitch.tv/oauth2/authorize"
BROWSER_PORT = 51588  # (Kick's is 51587)
BROWSER_REDIRECT = f"http://localhost:{BROWSER_PORT}/callback"
BROWSER_WAIT_S = 600.0


def browser_ready() -> bool:
    """Whether Sign In can use the browser way (else the pop-up uses the device code, filled in)."""
    return bool(client_id())


def browser_params(state: str, challenge: str) -> dict:
    """The Authorize page's address fields (service_signin.begin("twitch"))."""
    return {"client_id": client_id(), "redirect_uri": BROWSER_REDIRECT, "response_type": "code", "scope": SCOPES,
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}


def swap_browser_code(code: str, verifier: str) -> dict:
    """The code the browser brought back, for the sign-in, saved like a device sign-in. Raises TwitchAuthError."""
    cid = client_id()
    reply = _post(TOKEN_URL, {"client_id": cid, "code": code, "code_verifier": verifier,
                              "grant_type": "authorization_code", "redirect_uri": BROWSER_REDIRECT})
    if "error" in reply:
        message = str(reply["error"].get("message", "") or reply["error"])
        log.warning("twitch: browser sign-in refused when swapping the code (%s)", message)
        raise TwitchAuthError(f"Twitch sign-in failed: {message}")
    return _save_tokens(reply, cid, by="a browser sign-in")


def _mark(token: str) -> str:
    """A short mark for a refresh token in the log: the same token always gets the same mark, and the token can't
    be read back from it."""
    import hashlib

    return "#" + hashlib.sha256(token.encode()).hexdigest()[:8] if token else "(none)"


def _how_saved(tokens: dict) -> str:
    """When and by what the saved sign-in was written, for the log."""
    at = tokens.get("saved_at")
    if not at:
        return "saved before SprigCast noted when"
    import os

    when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(at)))
    run = "this run" if tokens.get("saved_pid") == os.getpid() else f"an earlier run (process {tokens.get('saved_pid')})"
    return f"saved {when} by {tokens.get('saved_by', '?')} in {run}"


def _save_tokens(reply: dict, cid: str, account: dict | None = None, by: str = "a sign-in") -> dict:
    import os

    tokens = {
        "access_token": reply["access_token"],
        "refresh_token": reply.get("refresh_token", ""),
        "expires_at": time.time() + int(reply.get("expires_in", 3600)) - 60,
        "scope": list(reply.get("scope") or []),
        # Why a saved sign-in stops working (Twitch "Invalid refresh token" twice in 2 days, owner's PC, build 19):
        # who wrote it and when goes with it, so the log can say
        "saved_at": time.time(), "saved_pid": os.getpid(), "saved_by": by,
    }
    if account is None:
        users = _get("/users", tokens["access_token"], cid).get("data") or []
        if not users:
            raise TwitchAuthError("Twitch didn't return your account.")
        account = {"login": users[0]["login"], "user_id": users[0]["id"]}
    tokens.update(login=account["login"], user_id=account["user_id"])
    global _turned_down
    _turned_down = ""  # a fresh sign-in (or renewal): not expired any more
    text = _dump(tokens)
    try:
        set_key(TOKEN_REF, text)
        _keep(text)
    except Exception as exc:  # (Dew 12-29: CredWrite 1783 showed only in the pop-up; Twitch stayed signed out 4 h)
        log.warning("twitch: the sign-in couldn't be saved (%s chars, by %s): %s: %s", len(text), by,
                    type(exc).__name__, exc)
        raise NotSaved(f"{type(exc).__name__}: {exc}") from exc
    _announce(account["login"])
    return tokens


# Using the account ----------------------------------------------------------------------


def connected_account() -> str | None:
    """The connected Twitch login name, or None."""
    tokens = _load()
    return tokens.get("login") if tokens else None


def disconnect() -> None:
    set_key(TOKEN_REF, "")
    _keep(None)
    _announce("")


# Who's connected, without opening the credential store ----------------------------------

LOGIN_SETTING = "twitch/login"  # the connected login name ("" = none), kept in QSettings: it isn't secret
_events = None


def account_events():
    """A Qt object whose `changed(str)` fires with the login name when Twitch is connected, "" when
    disconnected. Create it on the UI thread first (the Chat panel does), so signals land there."""
    global _events
    if _events is None:
        from PySide6.QtCore import QObject, Signal

        class _Events(QObject):
            changed = Signal(str)

        _events = _Events()
    return _events


def remembered_login() -> str | None:
    """The connected login from QSettings: None if never recorded (older installs), "" if not connected."""
    from PySide6.QtCore import QSettings

    value = QSettings().value(LOGIN_SETTING)
    return None if value is None else str(value)


# The login as last read, for callers that ask every half second (plugins' rewards, community._account): a
# QSettings read on the window's thread held it 460 ms during the New Year live (user's PC, build 17, Streamer
# Punishments' look_now). Kept LOGIN_KEPT_S, and replaced at once when the sign-in changes (_announce).
LOGIN_KEPT_S = 30.0
_login_kept: list = [None, -1e9]  # [login, read at (monotonic)]


def kept_login() -> str:
    """remembered_login() read at most once every LOGIN_KEPT_S ("" when not connected)."""
    import time

    now = time.monotonic()
    if now - _login_kept[1] < LOGIN_KEPT_S:
        return _login_kept[0]
    began = time.perf_counter()
    login = str(remembered_login() or "")
    ms = 1000 * (time.perf_counter() - began)
    if ms >= 50:
        log.info("twitch: reading the signed-in login took %.0f ms", ms)
    _login_kept[:] = [login, now]
    return login


def _announce(login: str) -> None:
    _login_kept[:] = [str(login or ""), __import__("time").monotonic()]
    try:
        from PySide6.QtCore import QSettings

        QSettings().setValue(LOGIN_SETTING, login)
    except Exception:
        return
    if _events is not None:
        _events.changed.emit(login)


# Windows Credential Manager keeps at most 2560 bytes an entry, and keyring saves it as UTF-16: 1280 characters.
# With the moderation and poll scopes of Dec 28 the sign-in's scope list alone was about 800 of them, and saving a
# new sign-in failed with "(1783, 'CredWrite', 'The stub received bad data.')" (user's PC, build 8). So the scopes
# are kept short ("~mm:warnings" for "moderator:manage:warnings") and the JSON without spaces.
WINDOWS_MAX_CHARS = 1280
_SHORT = (("moderator:manage:", "~mm:"), ("moderator:read:", "~mr:"), ("channel:manage:", "~cm:"),
          ("channel:read:", "~cr:"), ("channel:edit:", "~ce:"), ("user:", "~u:"))


def _short(scope: str) -> str:
    for long, short in _SHORT:
        if scope.startswith(long):
            return short + scope[len(long):]
    return scope


def _long(scope: str) -> str:
    for long, short in _SHORT:
        if scope.startswith(short):
            return long + scope[len(short):]
    return scope


def _dump(tokens: dict) -> str:
    """The saved sign-in as it goes in the password store: short scopes, no spaces."""
    out = {k: v for k, v in tokens.items() if k != "scope"}
    out["scopes"] = " ".join(_short(s) for s in tokens.get("scope") or [])
    text = json.dumps(out, separators=(",", ":"))
    if len(text) > WINDOWS_MAX_CHARS:  # still too long for Windows: the notes on who saved it can go
        out = {k: v for k, v in out.items() if k not in ("saved_at", "saved_pid", "saved_by", "renewing")}
        text = json.dumps(out, separators=(",", ":"))
    return text


# The sign-in as last read or saved here: (text, when). Reading the Mac's keychain took 329 ms on the window's thread
# at go-live (Maple, build 14, 24/7 Mac), and most readers only want the login or user id. Renewals read it fresh.
KEPT_S = 60.0
_kept: list = [None, -1e9]


def _keep(raw: str | None) -> None:
    _kept[0], _kept[1] = raw, time.monotonic()


def _load(fresh: bool = False) -> dict | None:
    if not fresh and time.monotonic() - _kept[1] < KEPT_S:
        raw = _kept[0]
    else:
        raw = get_key(TOKEN_REF)
        _keep(raw)
    if not raw:
        return None
    try:
        tokens = json.loads(raw)
    except ValueError:
        return None
    if isinstance(tokens, dict) and "scopes" in tokens:  # saved by _dump; older builds saved the "scope" list
        tokens["scope"] = [_long(s) for s in str(tokens.pop("scopes") or "").split()]
    return tokens


_turned_down = ""  # the refresh token Twitch last turned down: every call then failed on it again (build 18 PC log)
_refused_said = ""


def _say_refused(why: str) -> None:
    """Why the sign-in couldn't be renewed, once per reason (no token in it): build 18 said "sign-in expired" on
    every Twitch call for minutes and the log never said why (user's PC, 2026-12-17)."""
    global _refused_said
    if why != _refused_said:
        _refused_said = why
        log.warning("twitch: the sign-in couldn't be renewed (%s); connect Twitch again in Settings › Going Live › Destinations", why)


def renew_refused() -> bool:
    """Twitch turned down renewing the saved sign-in (it's expired until connected again): Settings › Going Live › Destinations then
    says so instead of a green tick (Dew, build 18). Cheap: nothing is read."""
    return bool(_turned_down)


def _refresh(tokens: dict, cid: str) -> dict:
    with _refresh_lock:
        latest = _load(fresh=True) or tokens
        if latest.get("refresh_token") != tokens.get("refresh_token") and latest.get("access_token"):
            return latest  # another refresh finished while this one waited: its token is the fresh one
        global _turned_down
        if not latest.get("refresh_token"):
            _say_refused("no refresh token is saved")
            _turned_down = "(none saved)"  # expired as well: Settings → Stream says so (renew_refused)
            raise TwitchAuthError("Twitch sign-in expired. Reconnect in Settings › Going Live › Destinations.")
        if _turned_down and _turned_down == latest["refresh_token"]:  # already refused: Twitch isn't asked again
            raise TwitchAuthError("Twitch sign-in expired. Reconnect in Settings › Going Live › Destinations.")
        import os

        old = _mark(latest["refresh_token"])
        log.info("twitch: renewing the sign-in (token %s, %s)", old, _how_saved(latest))
        # Noted before Twitch is asked: Twitch spends the old token on its answer, so a renewal that never saved
        # (SprigCast closed, the answer lost) shows at the next start as this note left behind
        _note_renewal(latest, {"since": time.time(), "pid": os.getpid(), "mark": old})  # not "token": that is hidden
        try:
            reply = _post(
                TOKEN_URL, {"client_id": cid, "grant_type": "refresh_token", "refresh_token": latest["refresh_token"]}
            )
        except TwitchAuthError as exc:
            log.warning("twitch: renewing the sign-in got no answer (%s): Twitch may have used token %s already", exc,
                        old)
            raise
        if "error" in reply:
            again = _load(fresh=True)  # another SprigCast (an update starting while the old one closes) used it first
            if again and again.get("refresh_token") != latest["refresh_token"] and again.get("access_token"):
                return again
            error = reply["error"] if isinstance(reply["error"], dict) else {"message": str(reply["error"])}
            if error.get("status") not in (400, 401):
                # Twitch busy (429, 5xx) or something in the way (a hotel Wi-Fi page): not a refusal, so the
                # sign-in isn't marked expired. Before, one 503 stopped events, rewards and chat sending until
                # Twitch was connected again by hand; the next call tries again.
                log.info("twitch: renewing the sign-in got Twitch answer %s; trying again on the next call",
                         error.get("status", "?"))
                _clear_renewal(latest)
                raise TwitchAuthError("Couldn't renew the Twitch sign-in right now. SprigCast tries again in a minute.")
            _say_refused(f"Twitch answered {error.get('status', '?')}: "
                         f"{str(error.get('message') or error.get('error') or 'no reason')[:120]}; token {old}, "
                         f"{_how_saved(latest)}{_unfinished(latest)}")
            _turned_down = latest["refresh_token"]
            _clear_renewal(latest)  # answered (no): nothing left unfinished
            raise TwitchAuthError("Twitch sign-in expired. Reconnect in Settings › Going Live › Destinations.")
        reply.setdefault("refresh_token", latest["refresh_token"])  # not every answer repeats it
        saved = _save_tokens(reply, cid, {"login": latest["login"], "user_id": latest["user_id"]}, by="a renewal")
        new = _mark(saved["refresh_token"])  # a short hash: the token itself never reaches the log
        log.info("twitch: sign-in renewed and saved (token %s -> %s)", old, new)
        _check_saved(saved)
        return saved


def _still_saved(tokens: dict) -> bool:
    """The saved sign-in is still this one (same refresh token): a note may be written over it. Another sign-in
    saved meanwhile (a renewal in another SprigCast, a fresh connect) is never written over with this older one."""
    now = _load(fresh=True)
    return now is None or now.get("refresh_token") == tokens.get("refresh_token")


def _note_renewal(tokens: dict, note: dict) -> None:
    """Saves the sign-in with a renewal under way noted in it (best effort: the renewal goes ahead regardless)."""
    try:
        if _still_saved(tokens):  # (called under _refresh_lock, so this process's renewals don't race it)
            set_key(TOKEN_REF, _dump({**tokens, "renewing": note}))
            _kept[1] = -1e9  # read fresh next time
    except Exception as exc:  # noqa: BLE001
        log.info("twitch: couldn't note the renewal before asking (%s)", exc)


def _clear_renewal(tokens: dict) -> None:
    try:
        if _still_saved(tokens):  # (called under _refresh_lock, so this process's renewals don't race it)
            set_key(TOKEN_REF, _dump({k: v for k, v in tokens.items() if k != "renewing"}))
            _kept[1] = -1e9
    except Exception as exc:  # noqa: BLE001
        log.info("twitch: couldn't clear the renewal note (%s)", exc)


def _check_saved(saved: dict) -> None:
    """Read a renewed sign-in back: if the store holds something else, save it again and say so (the Twitch
    sign-in lost at an update, 2026-12-23: the next renewal read the old token back 0.2 s after saving the new)."""
    try:
        back = _load(fresh=True) or {}
        if back.get("refresh_token") == saved.get("refresh_token"):
            return
        log.warning("twitch: the renewed sign-in didn't read back as saved (token %s read, %s saved); saving it "
                    "again", _mark(str(back.get("refresh_token") or "")), _mark(saved["refresh_token"]))
        set_key(TOKEN_REF, _dump(saved))
        _kept[1] = -1e9
    except Exception as exc:  # noqa: BLE001
        log.warning("twitch: couldn't read the renewed sign-in back (%s)", exc)


def _unfinished(tokens: dict) -> str:
    """A renewal noted in the saved sign-in that never saved its answer: why its token was already used."""
    note = tokens.get("renewing")
    if not isinstance(note, dict) or not note.get("since"):
        return ""
    import os

    when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(note["since"])))
    who = "this run" if note.get("pid") == os.getpid() else f"an earlier run (process {note.get('pid')})"
    return (f"; a renewal of token {note.get('mark')} started {when} in {who} and never saved its answer, so "
            f"Twitch had already used it")


def fetch_stream_key(cid: str | None = None) -> str:
    """Your current stream key, straight from Twitch. Refreshes the sign-in when needed."""
    cid = cid or client_id()
    tokens = _load()
    if not tokens:
        raise TwitchAuthError("No Twitch account connected.")
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _refresh(tokens, cid)
    path = f"/streams/key?broadcaster_id={tokens['user_id']}"
    try:
        data = _get(path, tokens["access_token"], cid)
    except PermissionError:
        tokens = _refresh(tokens, cid)
        data = _get(path, tokens["access_token"], cid)
    keys = data.get("data") or []
    if not keys or not keys[0].get("stream_key"):
        raise TwitchAuthError("Twitch didn't return a stream key.")
    return keys[0]["stream_key"]


# Reading as the signed-in account (store plugins) --------------------------------------------


class MissingScope(TwitchAuthError):
    """Signed in before SprigCast asked for this permission: connect Twitch again once."""


class RewardTaken(TwitchAuthError):
    """Your channel already has a reward of this name that another app made (Streamer.bot, StreamBridge...):
    Twitch allows one reward per name, and only the app that made a reward may change it."""

    def __init__(self, title: str):
        self.title = title
        super().__init__(f'Twitch already has a reward named "{title}" that another app made (Streamer.bot or '
                         "StreamBridge?). Turn that one off or rename it on Twitch, or give this one another name.")


def has_scope(scope: str) -> bool:
    tokens = _load()
    return bool(tokens) and scope in (tokens.get("scope") or [])


def access_token(cid: str | None = None) -> str:
    """A working access token for the signed-in account (renewed when it's old). Worker thread. Never logged."""
    cid = cid or client_id()
    tokens = _load()
    if not tokens or not tokens.get("access_token"):
        raise TwitchAuthError("Connect Twitch first (Settings › Going Live › Destinations).")
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _refresh(tokens, cid)
    return str(tokens["access_token"])


def helix_get(path_for, scope: str | None = None, cid: str | None = None) -> dict:
    """GET a Helix path as the signed-in account, refreshing the token when it's old or turned down.
    path_for(user_id) gives the path (most ask for your own id). Raises TwitchAuthError worded for the user:
    MissingScope when the sign-in predates `scope`."""
    cid = cid or client_id()
    tokens = _load()
    if not tokens:
        raise TwitchAuthError("Connect Twitch first (Settings › Going Live › Destinations).")
    if scope and scope not in (tokens.get("scope") or []):
        raise MissingScope("Connect Twitch again once to allow this (Settings › Going Live › Destinations).")
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _refresh(tokens, cid)
    try:
        return _get(path_for(str(tokens["user_id"])), tokens["access_token"], cid)
    except PermissionError:
        tokens = _refresh(tokens, cid)
        return _get(path_for(str(tokens["user_id"])), tokens["access_token"], cid)


def helix_send(method: str, path_for, body: dict | None = None, scope: str | None = None,
               cid: str | None = None, fill_id: str = "") -> dict:
    """POST (or another method) a Helix path as the signed-in account, as helix_get. Twitch's own reason comes
    back as a TwitchAuthError ("Channel is not live", "commercial is on cooldown"). fill_id: the body key that
    takes your own id."""
    cid = cid or client_id()
    tokens = _load()
    if not tokens:
        raise TwitchAuthError("Connect Twitch first (Settings › Going Live › Destinations).")
    if scope and scope not in (tokens.get("scope") or []):
        raise MissingScope("Connect Twitch again once to allow this (Settings › Going Live › Destinations).")
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _refresh(tokens, cid)

    def attempt(tok: dict) -> dict:
        uid = str(tok["user_id"])
        sent = {**body, fill_id: uid} if body is not None and fill_id else body
        return _send(method, path_for(uid), sent, tok["access_token"], cid)

    try:
        return attempt(tokens)
    except PermissionError:
        return attempt(_refresh(tokens, cid))


def start_ad(seconds: int) -> int:
    """Run an ad on your channel now (Twitch takes 30 to 180 s). The length Twitch runs, in seconds."""
    seconds = max(30, min(180, int(seconds)))
    reply = helix_send("POST", lambda uid: "/channels/commercial", {"broadcaster_id": "", "length": seconds},
                       scope=COMMERCIAL_SCOPE, fill_id="broadcaster_id")
    row = (reply.get("data") or [{}])[0]
    return int(row.get("length") or seconds)


RAID_LISTS = ("raid box", "followed", "category")
CATEGORY_PAGES = 5  # Twitch lists a category's busiest channels first, so look a few pages (500) deep


def _stream_pages(path: str, scope: str | None = None, pages: int = 1) -> list[dict]:
    rows: list[dict] = []
    cursor = ""
    for _ in range(pages):
        page = f"{path}&after={urllib.parse.quote(cursor)}" if cursor else path
        reply = helix_get(lambda uid, p=page: p.replace("{uid}", uid), scope=scope)
        rows += reply.get("data") or []
        cursor = str((reply.get("pagination") or {}).get("cursor") or "")
        if not cursor:
            break
    return rows


def _fewest(rows: list[dict], skip: set[str], least: int) -> dict | None:
    """The live channel with the fewest viewers (a random one of those tied)."""
    fine = [r for r in rows if str(r.get("user_id", "")) not in skip
            and str(r.get("user_login", "")).lower() not in skip and int(r.get("viewer_count") or 0) >= least]
    if not fine:
        return None
    low = min(int(r.get("viewer_count") or 0) for r in fine)
    return random.choice([r for r in fine if int(r.get("viewer_count") or 0) == low])


def find_raid(logins, followed: bool = True, category: bool = True, skip=(),
              missing: list | None = None) -> dict | None:
    """Who to raid, like StreamBridge's Raid Scout: your raid box first, then live channels you follow, then live
    channels in your own category. The first list with someone live wins, and from it the channel with the fewest
    viewers. {"id", "login", "name", "viewers", "game", "list"} or None. missing gets FOLLOWS_SCOPE when the
    sign-in predates it (the followed list is skipped then)."""
    own = str((_load() or {}).get("user_id", ""))
    leave_out = {own, *(str(n).strip().lower().lstrip("@#") for n in skip if str(n).strip())}
    names = [n for n in (str(x).strip().lower().lstrip("@#") for x in logins) if n]
    found: tuple[str, dict] | None = None
    for which in RAID_LISTS:
        try:
            if which == "raid box" and names:
                query = "&".join(f"user_login={urllib.parse.quote(n)}" for n in names[:100])
                row = _fewest(_stream_pages(f"/streams?first=100&{query}"), leave_out, 0)
            elif which == "followed" and followed:
                row = _fewest(_stream_pages("/streams/followed?user_id={uid}&first=100", FOLLOWS_SCOPE, 2),
                              leave_out, 1)
            elif which == "category" and category:
                mine = (helix_get(lambda uid: f"/streams?user_id={uid}").get("data") or [{}])[0]
                game = str(mine.get("game_id") or "")
                row = _fewest(_stream_pages(f"/streams?first=100&game_id={urllib.parse.quote(game)}",
                                            pages=CATEGORY_PAGES), leave_out, 1) if game else None
            else:
                row = None
        except MissingScope:
            if missing is not None:
                missing.append(FOLLOWS_SCOPE)
            row = None
        except TwitchAuthError as exc:
            log.info("twitch raid search: the %s list didn't load: %s", which, exc)
            row = None
        if row:
            found = (which, row)
            break
    if not found:
        return None
    which, row = found
    return {"id": str(row.get("user_id") or ""), "login": str(row.get("user_login") or ""),
            "name": str(row.get("user_name") or row.get("user_login") or ""),
            "viewers": int(row.get("viewer_count") or 0), "game": str(row.get("game_name") or ""), "list": which}


def raid_clip(user_id: str, longest: float = 60.0) -> dict | None:
    """One of this channel's most-watched clips no longer than `longest` seconds, picked at random from its top
    five: {"id", "title", "seconds"}. Twitch lists any channel's clips, but hands a clip's video file only to its
    owner, so it is shown with Twitch's own clip player (a web page)."""
    rows = helix_get(lambda uid: f"/clips?broadcaster_id={urllib.parse.quote(str(user_id))}&first=20").get("data") or []
    fine = []
    for row in rows:
        try:
            seconds = float(row.get("duration") or 0)
        except (TypeError, ValueError):
            continue
        if row.get("id") and 0 < seconds <= longest:
            fine.append((int(row.get("view_count") or 0), {"id": str(row["id"]), "seconds": seconds,
                                                           "title": str(row.get("title") or "").strip()}))
    fine.sort(key=lambda pair: pair[0], reverse=True)
    return random.choice(fine[:5])[1] if fine else None


def start_raid(target: dict) -> str:
    """Raid this channel (from find_raid). Its name."""
    to = str(target.get("id") or "")
    helix_send("POST", lambda uid: f"/raids?from_broadcaster_id={uid}&to_broadcaster_id={to}", None,
               scope=RAIDS_SCOPE)
    return str(target.get("name") or target.get("login") or "")


def twitch_channel(login: str) -> dict | None:
    """The Twitch channel called login ({"id", "login", "display_name", ...}), or None when there's none."""
    login = str(login or "").strip().lower().lstrip("@#")
    if not login:
        return None
    rows = helix_get(lambda uid: f"/users?login={urllib.parse.quote(login)}").get("data") or []
    return rows[0] if rows else None


def own_reward(title: str, cost: int, prompt: str) -> str:
    """The id of your channel point reward called title that SprigCast made (it makes it now if there's none).
    It asks the viewer for text and allows one redemption per viewer per stream. Twitch lets an app settle
    (fulfil or refund) only redemptions of rewards that app made."""
    return make_reward(title, cost, prompt, ask_text=True, per_viewer_per_stream=1)


COSTS: dict[str, int] = {}  # reward id -> its cost on Twitch when last looked (make_reward)


def make_reward(title: str, cost: int, prompt: str = "", ask_text: bool = False, per_viewer_per_stream: int = 0,
                also: tuple[str, ...] = (), known_id: str = "") -> str:
    """The id of a reward SprigCast made, found by the id it had before (known_id: still there whatever the streamer
    renamed it on Twitch), else by its title (or one of the `also` titles it may have now, such as "Pal holds the Fan
    Crown"), or made now. Only rewards SprigCast made are looked at: their redemptions are the ones it may fulfil or
    refund."""
    def mine(uid: str) -> str:
        return f"/channel_points/custom_rewards?broadcaster_id={uid}"

    names = {t.strip().lower() for t in (title, *also) if t}
    rows = helix_get(lambda uid: mine(uid) + "&only_manageable_rewards=true", scope=REWARDS_SCOPE).get("data") or []
    for row in rows:  # what each costs on Twitch now: a cost the streamer set there is shown, never written over
        if row.get("id") and isinstance(row.get("cost"), int):
            COSTS[str(row["id"])] = int(row["cost"])
    if known_id and any(str(row.get("id") or "") == known_id for row in rows):
        return known_id
    for row in rows:
        if str(row.get("title", "")).strip().lower() in names:
            return str(row.get("id") or "")
    # One of ours with a note after the name ("Throw a Jar (SprigCast)", named by hand when another app had the plain
    # name): that one, not a new reward or a clash (Dew, 2026-12-06: the Jar names lived in an edited plugin copy).
    plain = title[:45].strip().lower() + " ("
    noted = [row for row in rows if str(row.get("title", "")).strip().lower().startswith(plain)]
    if len(noted) == 1:
        return str(noted[0].get("id") or "")
    # Not one of ours: a reward of this name another app made blocks it (Twitch: one reward per name). Said in plain
    # words, nothing made under another name beside it (V1 build 8 swap: six rewards refused as duplicates).
    every = helix_get(mine, scope=REWARDS_SCOPE).get("data") or []
    if any(str(row.get("title", "")).strip().lower() == title[:45].strip().lower() for row in every):
        raise RewardTaken(title[:45])
    body: dict = {"title": title[:45], "cost": max(1, int(cost))}
    if prompt:
        body["prompt"] = prompt[:200]
    if ask_text:
        body["is_user_input_required"] = True
    if per_viewer_per_stream:
        body.update(is_max_per_user_per_stream_enabled=True, max_per_user_per_stream=int(per_viewer_per_stream))
    try:
        reply = helix_send("POST", mine, body, scope=REWARDS_SCOPE)
    except TwitchAuthError as exc:
        if "duplicate" in str(exc).lower():  # made between the look and the POST
            raise RewardTaken(title[:45]) from exc
        raise
    return str((reply.get("data") or [{}])[0].get("id") or "")


def change_reward(reward_id: str, title: str | None = None, cost: int | None = None,
                  paused: bool | None = None, enabled: bool | None = None) -> None:
    """Rename, reprice, pause (open) or hide (show) a reward SprigCast made."""
    body: dict = {}
    if enabled is not None:
        body["is_enabled"] = bool(enabled)  # off: viewers don't see it at all
    if title is not None:
        body["title"] = title[:45]
    if cost is not None:
        body["cost"] = max(1, int(cost))
    if paused is not None:
        body["is_paused"] = bool(paused)
    if body:
        helix_send("PATCH", lambda uid: f"/channel_points/custom_rewards?broadcaster_id={uid}"
                   f"&id={urllib.parse.quote(reward_id)}", body, scope=REWARDS_SCOPE)


def moderator_ids() -> set[str]:
    """The Twitch user ids of your channel's moderators (needs MODS_SCOPE: MissingScope until Twitch is connected
    again). Up to 100 a page, every page."""
    ids: set[str] = set()
    after = ""
    for _page in range(50):
        reply = helix_get(lambda uid: f"/moderation/moderators?broadcaster_id={uid}&first=100"
                          + (f"&after={urllib.parse.quote(after)}" if after else ""), scope=MODS_SCOPE)
        ids.update(str(row.get("user_id") or "") for row in reply.get("data") or [])
        after = str((reply.get("pagination") or {}).get("cursor") or "")
        if not after:
            break
    ids.discard("")
    return ids


def settle(reward_id: str, redemption_id: str, keep: bool) -> None:
    """Fulfil (keep the points) or refund one redemption of a reward SprigCast made. One already settled (by hand in
    Twitch's queue, or a reward set to skip the queue) is said as that, not as a failure (Dew, the user's stream
    2026-12-13: "settle didn't go through (... not marked as UNFULFILLED)" after a Read My Message)."""
    try:
        helix_send("PATCH", lambda uid: f"/channel_points/custom_rewards/redemptions?broadcaster_id={uid}"
                   f"&reward_id={urllib.parse.quote(reward_id)}&id={urllib.parse.quote(redemption_id)}",
                   {"status": "FULFILLED" if keep else "CANCELED"}, scope=REWARDS_SCOPE)
    except Exception as exc:  # (Twitch's reason comes back in the error's words)
        if "UNFULFILLED" not in str(exc):
            raise
        log.info("rewards: a redemption was already settled on Twitch (by hand in its queue, or the reward skips "
                 "the queue), so SprigCast left it %s", "kept" if keep else "as it was (no refund)")


def pause_reward(reward_id: str, paused: bool, cost: int | None = None) -> None:
    """Pause (or open) a reward SprigCast made; cost changes its price too."""
    body: dict = {"is_paused": bool(paused)}
    if cost is not None:
        body["cost"] = max(1, int(cost))
    helix_send("PATCH", lambda uid: f"/channel_points/custom_rewards?broadcaster_id={uid}"
               f"&id={urllib.parse.quote(reward_id)}", body, scope=REWARDS_SCOPE)


def settle_redemption(reward_id: str, user_id: str, keep: bool) -> bool:
    """Fulfil (keep) or refund the newest waiting redemption of this reward by this viewer. False: none found."""
    def where(uid: str) -> str:
        return (f"/channel_points/custom_rewards/redemptions?broadcaster_id={uid}"
                f"&reward_id={urllib.parse.quote(reward_id)}")

    rows = helix_get(lambda uid: where(uid) + "&status=UNFULFILLED&sort=NEWEST&first=50",
                     scope=REWARDS_SCOPE).get("data") or []
    row = next((r for r in rows if str(r.get("user_id", "")) == str(user_id)), None)
    if row is None:
        return False
    helix_send("PATCH", lambda uid: where(uid) + f"&id={urllib.parse.quote(str(row.get('id', '')))}",
               {"status": "FULFILLED" if keep else "CANCELED"}, scope=REWARDS_SCOPE)
    return True


# Sending chat -----------------------------------------------------------------------------


def can_send_chat() -> bool:
    """Was Twitch connected with permission to send chat? (Connections made before it was asked for weren't.)"""
    tokens = _load()
    return bool(tokens) and CHAT_SCOPE in (tokens.get("scope") or [])


def _post_json(path: str, body: dict, token: str, cid: str) -> dict:
    request = urllib.request.Request(
        f"{HELIX}{path}", data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "Client-Id": cid, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise PermissionError("token rejected") from exc
        try:
            message = json.loads(exc.read() or b"{}").get("message", "")
        except ValueError:
            message = ""
        if exc.code == 403:
            raise TwitchAuthError("Reconnect Twitch to send chat (Settings › Going Live › Destinations).") from exc
        raise TwitchAuthError(f"Twitch said {exc.code}: {message or 'could not send'}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TwitchAuthError(f"Couldn't reach Twitch: {exc}") from exc


def send_chat(channel: str, text: str, cid: str | None = None) -> None:
    """Say `text` in `channel`'s chat as the connected account. Raises TwitchAuthError worded for the user."""
    cid = cid or client_id()
    tokens = _load()
    if not tokens:
        raise TwitchAuthError("Connect Twitch to send chat.")
    if CHAT_SCOPE not in (tokens.get("scope") or []):
        raise TwitchAuthError("Reconnect Twitch once so SprigCast may send chat (Settings › Going Live › Destinations).")
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _refresh(tokens, cid)
    channel = channel.lower().lstrip("#")

    def attempt(tok: dict) -> dict:
        broadcaster = tok["user_id"]
        if channel != str(tok.get("login", "")).lower():
            users = _get(f"/users?login={urllib.parse.quote(channel)}", tok["access_token"], cid).get("data") or []
            if not users:
                raise TwitchAuthError(f"No Twitch channel called {channel}.")
            broadcaster = users[0]["id"]
        return _post_json("/chat/messages", {"broadcaster_id": broadcaster, "sender_id": tok["user_id"],
                                             "message": text[:500]}, tok["access_token"], cid)

    try:
        reply = attempt(tokens)
    except PermissionError:
        reply = attempt(_refresh(tokens, cid))
    sent = (reply.get("data") or [{}])[0]
    if not sent.get("is_sent", False):
        reason = (sent.get("drop_reason") or {}).get("message") or "Twitch didn't post it"
        raise TwitchAuthError(reason)


# Moderating chat ---------------------------------------------------------------------------


class NeedsReconnect(TwitchAuthError):
    """Twitch was connected before SprigCast asked for this: connecting again once allows it."""


def _send(method: str, path: str, body: dict | None, token: str, cid: str) -> dict:
    head = {"Authorization": f"Bearer {token}", "Client-Id": cid}
    if body is not None:
        head["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{HELIX}{path}", data=None if body is None else json.dumps(body).encode(),
                                     method=method, headers=head)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read()
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise PermissionError("token rejected") from exc
        try:
            message = str(json.loads(exc.read() or b"{}").get("message", ""))
        except ValueError:
            message = ""
        if exc.code == 403:
            raise TwitchAuthError("You're not a moderator in this chat.") from exc
        if exc.code == 404:
            raise NotFound(_plain(message) or "Twitch has no such thing") from exc
        raise TwitchAuthError(_plain(message) or f"Twitch said {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TwitchAuthError(f"Couldn't reach Twitch: {exc}") from exc


def _plain(message: str) -> str:
    """Twitch's own reason, in short words where SprigCast knows it."""
    low = message.lower()
    if "already banned" in low:
        return "Already banned."
    if "may not be banned" in low or "cannot be banned" in low:
        return "Twitch won't ban or time out that account."
    if "message" in low and ("not found" in low or "too old" in low or "broadcaster" in low or "moderator" in low):
        return "Twitch won't delete that message (too old, or from a moderator)."
    return message[:120]


MOD_ACTIONS = ("timeout", "ban", "delete", "block", "unban")


def moderate(channel: str, action: str, *, user_id: str = "", message_id: str = "", seconds: int = 0,
             cid: str | None = None) -> None:
    """Time out or ban an account in `channel`'s chat, delete one message there, or block an account, as the
    connected account. Worker thread. Raises TwitchAuthError worded for the user (NeedsReconnect when the
    connection is older than this permission)."""
    if action not in MOD_ACTIONS:
        raise ValueError(action)
    cid = cid or client_id()
    tokens = _load()
    if not tokens:
        raise NeedsReconnect("Sign in to Twitch to moderate chat.")
    needed = MOD_SCOPES[2] if action == "block" else MOD_SCOPES[1] if action == "delete" else MOD_SCOPES[0]
    if needed not in (tokens.get("scope") or []):
        raise NeedsReconnect("Sign in to Twitch again once to allow moderation (Settings › Going Live › Destinations).")
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _refresh(tokens, cid)
    channel = channel.lower().lstrip("#")
    quote = urllib.parse.quote

    def attempt(tok: dict) -> None:
        if action == "block":
            _send("PUT", f"/users/blocks?target_user_id={quote(user_id)}", None, tok["access_token"], cid)
            return
        broadcaster = tok["user_id"]
        if channel != str(tok.get("login", "")).lower():
            users = _get(f"/users?login={quote(channel)}", tok["access_token"], cid).get("data") or []
            if not users:
                raise TwitchAuthError(f"No Twitch channel called {channel}.")
            broadcaster = users[0]["id"]
        where = f"broadcaster_id={broadcaster}&moderator_id={tok['user_id']}"
        if action == "delete":
            _send("DELETE", f"/moderation/chat?{where}&message_id={quote(message_id)}", None, tok["access_token"], cid)
            return
        if action == "unban":
            _send("DELETE", f"/moderation/bans?{where}&user_id={quote(user_id)}", None, tok["access_token"], cid)
            return
        data: dict = {"user_id": user_id}
        if action == "timeout":
            data["duration"] = max(1, min(int(seconds), 1_209_600))  # Twitch's longest timeout is two weeks
        _send("POST", f"/moderation/bans?{where}", {"data": data}, tok["access_token"], cid)

    try:
        try:
            attempt(tokens)
        except PermissionError:
            attempt(_refresh(tokens, cid))
    except PermissionError as exc:
        raise NeedsReconnect("Sign in to Twitch again to allow moderation (Settings › Going Live › Destinations).") from exc
    log.info("twitch chat: %s done", action)  # in the logbook, no names


# The mod bar --------------------------------------------------------------------------------------------

CHAT_MODES = ("slow_mode", "follower_mode", "subscriber_mode", "emote_mode")
SLOW_SECONDS = 30  # Slow on: one message every 30 seconds (Twitch allows 3 to 120)


def _as_moderator(channel: str, scope: str, call, cid: str | None = None):
    """call(token, where, broadcaster_id) as the connected account in `channel`'s chat, where = the
    broadcaster_id and moderator_id query. NeedsReconnect when the connection is older than `scope`."""
    cid = cid or client_id()
    tokens = _load()
    if not tokens:
        raise NeedsReconnect("Sign in to Twitch to moderate chat.")
    if scope not in (tokens.get("scope") or []):
        raise NeedsReconnect("Sign in to Twitch again once to allow the mod bar (Settings › Going Live › Destinations).")
    if time.time() >= float(tokens.get("expires_at", 0)):
        tokens = _refresh(tokens, cid)
    channel = channel.lower().lstrip("#")

    def attempt(tok: dict):
        broadcaster = tok["user_id"]
        if channel != str(tok.get("login", "")).lower():
            users = _get(f"/users?login={urllib.parse.quote(channel)}", tok["access_token"], cid).get("data") or []
            if not users:
                raise TwitchAuthError(f"No Twitch channel called {channel}.")
            broadcaster = users[0]["id"]
        return call(tok["access_token"], f"broadcaster_id={broadcaster}&moderator_id={tok['user_id']}", cid)

    try:
        try:
            return attempt(tokens)
        except PermissionError:
            return attempt(_refresh(tokens, cid))
    except PermissionError as exc:
        raise NeedsReconnect("Sign in to Twitch again to allow the mod bar (Settings › Going Live › Destinations).") from exc


def chat_modes(channel: str) -> dict:
    """{"slow_mode", "follower_mode", "subscriber_mode", "emote_mode", "shield": bool} for `channel`. Worker."""
    def call(token, where, cid):
        found = (_send("GET", f"/chat/settings?{where}", None, token, cid).get("data") or [{}])[0]
        out = {mode: bool(found.get(mode)) for mode in CHAT_MODES}
        try:
            shield = (_send("GET", f"/moderation/shield_mode?{where}", None, token, cid).get("data") or [{}])[0]
            out["shield"] = bool(shield.get("is_active"))
        except TwitchAuthError:
            out["shield"] = False
        return out

    return _as_moderator(channel, SETTINGS_SCOPE, call)


def set_chat_mode(channel: str, mode: str, on: bool) -> None:
    """Turn one of CHAT_MODES, or "shield", on or off in `channel`'s chat. Worker."""
    if mode == "shield":
        _as_moderator(channel, SHIELD_SCOPE, lambda token, where, cid: _send(
            "PUT", f"/moderation/shield_mode?{where}", {"is_active": bool(on)}, token, cid))
    elif mode in CHAT_MODES:
        body: dict = {mode: bool(on)}
        if mode == "slow_mode" and on:
            body["slow_mode_wait_time"] = SLOW_SECONDS
        _as_moderator(channel, SETTINGS_SCOPE, lambda token, where, cid: _send(
            "PATCH", f"/chat/settings?{where}", body, token, cid))
    else:
        raise ValueError(mode)
    log.info("twitch chat: %s %s", mode, "on" if on else "off")


def chat_settings(channel: str) -> dict:
    """Twitch's whole chat settings for `channel` (slow_mode_wait_time, follower_mode_duration...), plus "shield".
    Worker."""
    def call(token, where, cid):
        found = dict((_send("GET", f"/chat/settings?{where}", None, token, cid).get("data") or [{}])[0])
        try:
            shield = (_send("GET", f"/moderation/shield_mode?{where}", None, token, cid).get("data") or [{}])[0]
            found["shield"] = bool(shield.get("is_active"))
        except TwitchAuthError:
            found["shield"] = False
        return found

    return _as_moderator(channel, SETTINGS_SCOPE, call)


def set_chat_settings(channel: str, body: dict) -> None:
    """PATCH Twitch's chat settings with `body` (any of slow_mode, slow_mode_wait_time, follower_mode,
    follower_mode_duration, subscriber_mode, emote_mode). Worker."""
    _as_moderator(channel, SETTINGS_SCOPE, lambda token, where, cid: _send(
        "PATCH", f"/chat/settings?{where}", body, token, cid))
    log.info("twitch chat: settings changed (%s)", ", ".join(sorted(body)))


def clear_chat(channel: str) -> None:
    """Remove every message in `channel`'s chat (Twitch's /clear). Worker."""
    _as_moderator(channel, MOD_SCOPES[1], lambda token, where, cid: _send(
        "DELETE", f"/moderation/chat?{where}", None, token, cid))
    log.info("twitch chat: cleared")
