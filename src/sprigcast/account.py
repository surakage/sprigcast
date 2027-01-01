"""A SprigCast account (optional, user 2026-12-30): a profile, linked sign-ins and settings backups.

SprigCast works the same without one. The service is integrations/account (account.slothbloom.com); its README
has every call. Signing in reuses a sign-in SprigCast already keeps (Twitch, YouTube, Kick, TikTok, and Discord's SlothBloom sign-in):

1. SprigCast's sign-in helper turns that sign-in into a 10-minute identity note (POST /v1/identity; for TikTok a
   refresh with identity=1, the only way TikTok allows).
2. The account service trades the note for an account session (POST /v1/session). No account yet: NoAccount, and
   the screen shows the make-an-account step, then sign_in(service, create=True). Two-step on: CodeNeeded, then
   sign_in(service, code=...).
3. The session is kept in the system's password store (output/keys.py), never in a file or the log.

Backups are one gzip of the gardens (blooms and their sprigs), the plugin settings files in SETTINGS_FILES and
the options that travel (app/settings_file.py) plus Look. Never stream keys, sign-ins, tokens or passwords:
those live in the password store, and any field named like one is taken out again (_scrub). Viewer data (catches,
points, notes, chat) isn't a setting and stays on this computer. A backup is made after a change, at most every
10 minutes, never while live or recording (busy), and only with auto backup on.

Every call that talks to the service blocks: run it on a worker. `changed` is called (on that worker) after the
account, the session or the backups change; the screen re-reads state() on the window thread.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

ACCOUNT_URL = "https://account.slothbloom.com"  # SPRIGCAST_ACCOUNT_URL overrides it for testing
IDENTITY_PATH = "/v1/identity"  # on the sign-in helper (service_signin.helper_url() is its /v1/token)
SESSION_REF = "account/session"  # output/keys.py: {"session", "expires_at"}
# (user 2026-12-31 "the account load is not instant") the last account seen and its picture, kept on this PC so the
# page and the top bar show them at once while the service is read again. Sealed with a key from the password store
# (user 2026-12-30: "encrypt the data make sure nothing can be leaked"): the file alone says nothing.
SEEN_REF = "account/seen_key"
GARDEN_LABEL = "Garden: "  # a version 3 backup's label: the garden it holds (older ones hold the PC's name)
SEEN_FILE = "account-seen.bin"
AUTO_KEY = "account/auto_backup"  # QSettings: back up after a change (on unless turned off)
MADE_KEY = "account/backup_version"  # QSettings: the backup version this PC last made (1 left out Main: make a new one)
TIMEOUT = 20
SERVICES = ("twitch", "youtube", "kick", "tiktok", "discord")  # Discord: the SlothBloom membership sign-in
BACKUP_GAP_S = 600.0  # the service takes one backup per 10 minutes (429 too_soon)
BACKUP_MAX = 256 * 1024
PICTURE_PX = 256
FORMAT, VERSION = "sprigcast-backup", 3  # 2: every garden in gardens.json; 3: the open garden only (user 12-31)
# plugins-data files that are settings only (no viewers, counts or chat in them)
SETTINGS_FILES = ("auto-mod.json", "bot-defense.json", "chat-bot.json", "chat-bot-extras.json",
                  "chat-bot-helpers.json", "chat-bot-emote-games.json", "chat-ai.json", "extension-perks.json",
                  "key-lights.json", "reward-blooms.json", "reward-picks.json", "phone-viewers.json")
LOOK_GROUP = "look/"
LEFT_OUT_KEYS = ("offline_locked",)  # bot-defense.json: this computer's state, not a setting
_SECRET = re.compile(r"(token|secret|passw|api_?key|stream_?key|webhook|session|cookie|auth|credential|bearer"
                     r"|private_?key|(^|[_-])key$|(^|[_-])pin$|^key$|^pin$)", re.I)
_SECRET_PARAM = re.compile(r"(token|key|secret|auth|sig|access|pass|session|code)", re.I)  # in a link's ?query
# A path part that looks made, not named (an alert box's id, a stream key): 16+ letters and digits mixed
_MADE_PART = re.compile(r"^(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9_.~=-]{16,}$")
STREAM_LINKS = ("rtmp://", "rtmps://", "srt://", "rist://")


class AccountError(Exception):
    """Something to show the streamer, in their words. str() never holds a token."""


class NeedsSignIn(AccountError):
    """No kept sign-in for that place (or it ran out): run the place's own sign-in, then try again."""

    def __init__(self, service: str):
        super().__init__(f"Sign in with {_label(service)} first.")
        self.service = service


class NoAccount(AccountError):
    """This sign-in has no account: show the make-an-account step (13 or older), then sign_in(create=True)."""

    def __init__(self) -> None:
        super().__init__("No SprigCast account uses this sign-in yet.")


class CodeNeeded(AccountError):
    """Two-step is on: ask for the 6-digit code (or a recovery code) and send it again with code=."""

    def __init__(self) -> None:
        super().__init__("Enter the code from your authenticator app.")


class TooSoon(AccountError):
    """(Dew, build 16) The service keeps one backup per 10 minutes: not a failure. next_at: epoch seconds when the
    next one can be made; ago: seconds since the last one."""

    def __init__(self, next_at: float, ago: float) -> None:
        super().__init__(WORDS["too_soon"])
        self.next_at, self.ago = next_at, ago


class SignInAgain(AccountError):
    """A careful action needs a sign-in in the last 15 minutes: sign in again, then repeat it. can_wait: Delete
    Account can instead start a delete that runs in 24 hours (delete_account(wait=True))."""

    def __init__(self, can_wait: bool = False) -> None:
        super().__init__("Sign in again to do that.")
        self.can_wait = can_wait


class SignedOut(AccountError):
    def __init__(self) -> None:
        super().__init__("You're signed out of your SprigCast account.")


WORDS = {  # the service's error words, for the streamer
    "too_soon": "A backup was made in the last 10 minutes. Try again later.",
    "storage_full": "Backups can't be kept right now. Try again later.",
    "linked_elsewhere": "That sign-in belongs to another SprigCast account.",
    "last_link": "Keep at least one sign-in linked.",
    "locked": "Too many wrong codes. Try again in an hour.",
    "wrong_code": "That code didn't work.",
    "too_big": "That's too big to keep.",
    "not_set_up": "SprigCast accounts aren't open yet.",
    "rate_limited": "Too many tries. Wait a minute.",
    "slow_down": "Too many tries. Wait a minute.",
    # (user's build 14 try, 2026-12-31) the screen had old details: say what's true, never a bare number
    "already_on": "Two-step sign-in is already on.",
    "not_on": "Two-step sign-in is already off.",
    "no_setup": "Start turning on two-step sign-in again.",
    "too_many_links": "That's as many sign-ins as an account can have.",
    "invalid_name": "That name can't be used.",
    "invalid_picture": "That picture can't be used.",
    # Sign In a Phone (2027-01-01)
    "ran_out": "That code ran out. Make a new one.",
    "used": "That code was already used. Make a new one.",
    "not_asking": "No phone is waiting for an answer.",
    "not_found": "That isn't there any more.",
}


def _label(service: str) -> str:
    return {"twitch": "Twitch", "youtube": "YouTube", "kick": "Kick", "tiktok": "TikTok",
            "discord": "Discord"}.get(service, service)


def base_url() -> str:
    return os.environ.get("SPRIGCAST_ACCOUNT_URL", "").strip().rstrip("/") or ACCOUNT_URL


# The place's own sign-in -> an identity note -----------------------------------------------------------


def _place_token(service: str) -> str:
    """A working access token from the sign-in SprigCast keeps for that place (renewed if it ran out)."""
    if service == "discord":  # the SlothBloom membership sign-in (slothbloom_ai), scope identify
        from sprigcast import slothbloom_ai

        try:
            return slothbloom_ai._access()
        except slothbloom_ai.AIError as exc:
            raise NeedsSignIn(service) from exc
    if service == "twitch":
        from sprigcast.output import twitch_auth

        try:
            return twitch_auth.access_token()
        except twitch_auth.TwitchAuthError as exc:
            raise NeedsSignIn(service) from exc
    from sprigcast.output import stream_details

    try:
        return stream_details.access_token(service)
    except stream_details.DetailsError as exc:
        raise NeedsSignIn(service) from exc


def identity_for(service: str) -> dict:
    """{"identity", "place", "name"} for the kept sign-in of `service`."""
    from sprigcast.output import service_signin
    from sprigcast.output.oauth_loopback import HELPER_TIMEOUT, SignInError, post_form

    if service not in SERVICES:
        raise AccountError(f"{_label(service)} can't sign in to an account yet.")
    try:
        if service == "tiktok":
            from sprigcast.output import stream_details

            try:
                reply = stream_details.refresh_with_identity("tiktok")
            except stream_details.DetailsError as exc:
                raise NeedsSignIn(service) from exc
        else:
            url = service_signin.helper_url().rsplit("/v1/", 1)[0] + IDENTITY_PATH
            reply = post_form(url, {"service": service, "access_token": _place_token(service)},
                              "SprigCast's sign-in helper", timeout=HELPER_TIMEOUT, tries=2)
    except SignInError as exc:
        raise AccountError("Couldn't reach SprigCast's sign-in helper. Try again in a minute.") from exc
    if not reply.get("identity"):
        error = str(reply.get("error") or "")
        log.info("account: no identity note for %s (%s)", service, error or "none in the answer")
        if error in ("invalid_token", "unauthorized") or reply.get("status") == 401:
            raise NeedsSignIn(service)
        raise AccountError(WORDS.get(error, "Couldn't check that sign-in. Try again in a minute."))
    return reply


# Talking to the account service ------------------------------------------------------------------------


def _call(method: str, path: str, body: Any = None, session: str = "", raw: bytes | None = None,
          headers: dict | None = None, want_bytes: bool = False) -> tuple[int, Any]:
    from sprigcast.output.oauth_loopback import HEADERS

    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    send = {"Accept": "application/json", **HEADERS, **(headers or {})}
    if raw is None and body is not None:
        send["Content-Type"] = "application/json"
    if session:
        send["Authorization"] = f"Bearer {session}"
    request = urllib.request.Request(base_url() + path, data=data, method=method, headers=send)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            got = response.read()
            return response.status, got if want_bytes else json.loads(got or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            answer = json.loads(exc.read() or b"{}")
        except ValueError:
            answer = {}
        return exc.code, answer if isinstance(answer, dict) else {}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        log.info("account: no answer for %s %s (%s)", method, path.split("/")[2] if path.count("/") > 1 else path,
                 type(exc).__name__)
        raise AccountError("Couldn't reach SprigCast accounts. Check the internet and try again.") from exc


def _refusal(status: int, answer: Any) -> AccountError:
    error = str(answer.get("error") or "") if isinstance(answer, dict) else ""
    if error == "code_needed":
        return CodeNeeded()
    if error == "sign_in_again":
        return SignInAgain(bool(answer.get("can_wait")))
    if error == "no_account":
        return NoAccount()
    if status == 401:
        return SignedOut()
    return AccountError(WORDS.get(error, f"SprigCast accounts said no ({status}). Try again in a minute."))


class Account:
    """One for the app (one()); tests make their own with a fake `call`, `keys` and `config`."""

    def __init__(self, config: Path | None = None, call=_call, keys=None, settings=None, clock=time.time):
        self._config = config
        self._call = call
        self._keys = keys
        self._settings = settings
        self._clock = clock
        self._lock = threading.Lock()
        self.account: dict | None = None  # the last account the service sent
        self._seen: tuple[dict | None, bytes] | None = None  # what remembered() gave, read once
        self.problem = ""
        self.busy: Callable[[], bool] = lambda: False  # live or recording (the window sets it)
        self.changed: Callable[[], None] = lambda: None
        self._note: tuple[str, dict, float] | None = None  # (service, identity note, until): kept for code/create
        self._backup_due = 0.0  # a change waits for a backup from this time (0: nothing waits)
        self._last_backup = 0.0

    # The session ----------------------------------------------------------------------------------------

    def _store(self):
        if self._keys is not None:
            return self._keys
        from sprigcast.output import keys

        return keys

    def _session(self) -> str:
        raw = self._store().get_key(SESSION_REF)
        try:
            kept = json.loads(raw) if raw else {}
        except ValueError:
            kept = {}
        if not isinstance(kept, dict) or float(kept.get("expires_at", 0)) <= self._clock():
            return ""
        return str(kept.get("session") or "")

    def _keep_session(self, session: str, expires_in: Any) -> None:
        if not session:
            self._store().set_key(SESSION_REF, "")
            return
        try:
            life = int(expires_in)
        except (TypeError, ValueError):
            life = 30 * 86400
        self._store().set_key(SESSION_REF, json.dumps({"session": session, "expires_at": self._clock() + life - 60}))

    def signed_in(self) -> bool:
        return bool(self._session())

    def _me(self, method: str, path: str = "", body: Any = None, **kw) -> Any:
        session = self._session()
        if not session:
            raise SignedOut()
        if method == "GET" and not path:  # a session from before the device list gets its row with this kind
            kw["headers"] = {**kw.get("headers", {}), "x-device-kind": device_kind()}
        status, answer = self._call(method, "/v1/me" + path, body, session=session, **kw)
        if status == 401 and isinstance(answer, dict) and answer.get("error") not in ("code_needed", "sign_in_again",
                                                                                      "wrong_code"):
            self._keep_session("", 0)
            self.account = None
            self._seen = None
            self.forget_seen()
            self.changed()
        if status >= 400:
            # (Dew, build 14 log) the step, the status and the service's word (never a code, a token or a name)
            word = str(answer.get("error") or "") if isinstance(answer, dict) else ""
            log.info("account: %s /v1/me%s said %d %s", method, re.sub(r"/[0-9a-f]{16,}|/\d{6,}", "/…", path), status,
                     word if re.fullmatch(r"[a-z_]{1,32}", word) else "?")
            if isinstance(answer, dict) and answer.get("error") in ("already_on", "not_on", "no_setup"):
                self._reread()  # the screen showed old details: read them again so it shows the truth
            raise _refusal(status, answer)
        if isinstance(answer, dict):
            if answer.get("session"):  # renewed in its last week, or a fresh one after two-step changes
                self._keep_session(answer["session"], answer.get("session_expires_in"))
            if "links" in answer:
                self.account = answer
                self.remember(view=answer)
        return answer

    # The last account seen, kept on this PC (sealed) ---------------------------------------------------------

    def _seen_key(self, make: bool) -> bytes:
        raw = self._store().get_key(SEEN_REF) or ""
        try:
            key = bytes.fromhex(raw)
        except ValueError:
            key = b""
        if len(key) != 32 and make:
            key = os.urandom(32)
            self._store().set_key(SEEN_REF, key.hex())
        return key if len(key) == 32 else b""

    def remembered(self) -> tuple[dict | None, bytes]:
        """(the account last seen, its picture's bytes) from this PC, or (None, b"") when there's none or it can't
        be opened (another PC's file, a lost key)."""
        try:
            sealed = (self._config_dir() / SEEN_FILE).read_bytes()
        except OSError:
            return None, b""
        key = self._seen_key(False)
        opened = _open_sealed(key, sealed) if key else None
        try:
            kept = json.loads(opened) if opened else {}
        except ValueError:
            kept = {}
        view = kept.get("account") if isinstance(kept, dict) and isinstance(kept.get("account"), dict) else None
        try:
            picture = base64.b64decode(str(kept.get("picture") or "")) if isinstance(kept, dict) else b""
        except ValueError:
            picture = b""
        return view, picture

    def remember(self, view: dict | None = None, picture: bytes | None = None) -> None:
        """Keep the account just read and/or its picture (None: keep what's kept; b"": no picture)."""
        old_view, old_picture = self._seen if self._seen is not None else self.remembered()
        keep_view = view if view is not None else old_view
        keep_picture = old_picture if picture is None else picture
        if self._seen is not None and (keep_view, keep_picture) == self._seen:
            return  # nothing new: no write
        self._seen = (keep_view, keep_picture)
        body = {"account": keep_view, "picture": base64.b64encode(keep_picture).decode()}
        path = self._config_dir() / SEEN_FILE
        try:
            part = path.with_name(path.name + ".part")
            part.write_bytes(_seal(self._seen_key(True), json.dumps(body, separators=(",", ":")).encode()))
            os.replace(part, path)
        except OSError:
            log.info("account: the last account seen couldn't be kept on this PC")

    def forget_seen(self) -> None:
        try:
            (self._config_dir() / SEEN_FILE).unlink(missing_ok=True)
        except OSError:
            pass
        self._store().set_key(SEEN_REF, "")

    # What the screen reads ------------------------------------------------------------------------------

    def state(self) -> dict:
        """For the screen (no network): signed in or not, the last account seen, auto backup, any problem."""
        signed = self.signed_in()
        if signed and self._seen is None:
            self._seen = self.remembered()
        seen = self._seen if signed and self._seen else (None, b"")
        return {"signed_in": signed, "account": self.account, "seen": seen[0] if self.account is None else None,
                "seen_picture": seen[1],
                "auto_backup": self.auto_backup(),
                "problem": self.problem, "services": list(SERVICES)}

    def refresh(self) -> dict:
        """Read the account again (worker)."""
        answer = self._me("GET")
        if answer.get("backups") and str(self._q().value(MADE_KEY, 1)) != str(VERSION) and self.auto_backup():
            self._backup_due = self._clock()  # (Dew) the last one is the old kind, without Main: a whole one soon
        self.changed()
        return answer

    def _reread(self) -> None:
        """After a change whose answer isn't the whole account (two-step, recovery codes, a refusal that shows the
        screen was out of date): read it again, so two_step and recovery_codes_left are what the service holds.
        (User's build 14 try, 2026-12-31: two-step went on but the page still said off and "None yet".)"""
        try:
            self._me("GET")
        except AccountError:
            log.info("account: couldn't read the account again after a change")

    # Signing in -----------------------------------------------------------------------------------------

    def _identity(self, service: str) -> dict:
        kept = self._note
        if kept and kept[0] == service and kept[2] > self._clock():
            return kept[1]
        note = identity_for(service)
        life = min(600, int(note.get("identity_expires_in") or 600))
        self._note = (service, note, self._clock() + life - 30)
        return note

    def sign_in(self, service: str, code: str = "", create: bool = False) -> dict:
        """Sign in with the kept sign-in of `service` (worker). Raises NeedsSignIn, NoAccount, CodeNeeded."""
        note = self._identity(service)
        body: dict[str, Any] = {"identity": note["identity"], "device": device_kind()}
        if code:
            body["code"] = code.strip().replace(" ", "")
        if create:
            body["create"] = True
        status, answer = self._call("POST", "/v1/session", body)
        if status >= 400:
            raise _refusal(status, answer)
        self._note = None
        self._keep_session(str(answer.get("session") or ""), answer.get("session_expires_in"))
        self.account = answer.get("account") if isinstance(answer.get("account"), dict) else None
        self.problem = ""
        log.info("account: signed in with %s%s", service, " (new account)" if answer.get("created") else "")
        self.changed()
        return answer

    def recover(self, code: str, service: str) -> dict:
        """Lost a sign-in or the authenticator: a recovery code with any sign-in links it and signs in."""
        note = self._identity(service)
        status, answer = self._call("POST", "/v1/recover", {"identity": note["identity"], "code": code.strip(),
                                                           "device": device_kind()})
        if status >= 400:
            raise _refusal(status, answer)
        self._note = None
        self._keep_session(str(answer.get("session") or ""), answer.get("session_expires_in"))
        self.account = answer.get("account") if isinstance(answer.get("account"), dict) else self.account
        log.info("account: signed in with a recovery code")
        self.changed()
        return answer

    def sign_out(self) -> None:
        """Forget the session on this computer only (no network)."""
        self._keep_session("", 0)
        self.account = None
        self._note = None
        self._seen = None
        self.forget_seen()
        log.info("account: signed out here")
        self.changed()

    def sign_out_everywhere(self) -> None:
        self._me("POST", "/sign-out-everywhere", {})
        self.sign_out()

    # Devices and Sign In a Phone (2027-01-01) ---------------------------------------------------------------

    def devices(self) -> list[dict] | None:
        """[{id, kind, last_used, this}] from the last account read; None when the service has no device list."""
        view = self.account or {}
        found = view.get("devices")
        return [dict(one) for one in found if isinstance(one, dict)] if isinstance(found, list) else None

    def sign_out_device(self, device_id: str) -> dict:
        """Sign out one device (a lost phone). It clears its own sign-ins the next time it goes online."""
        answer = self._me("DELETE", f"/devices/{_safe_id(device_id)}", {})
        log.info("account: signed out a device")
        if isinstance(answer, dict) and "links" not in answer:  # this device's own id
            self.sign_out()
        return answer

    # Chat away from home (2027-01-01) -------------------------------------------------------------------------

    def share_chat(self, names: dict, live: bool) -> None:
        """While a phone is signed in to this account, keep the account's chat names (this PC's own channels: Twitch,
        Kick, YouTube; never a token) and live yes/no up to date, so the phone can show the chat away from home.
        Sends on a change (at most every 30 s unless live changed) and once a day; removes them when no phone is
        left. Runs on a worker (the account tick)."""
        if not self.signed_in():
            return
        phones = [d for d in (self.devices() or []) if d.get("kind") in ("android", "iphone", "ipad")]
        body: dict[str, Any] = {}
        if phones:
            body = {p: str(names.get(p) or "") for p in ("twitch", "kick", "youtube") if names.get(p)}
            if body:
                body["live"] = bool(live)
        sent, at = getattr(self, "_chat_sent", (None, 0.0))
        now = self._clock()
        if not body and not sent and not (self.account or {}).get("chat"):
            return  # nothing kept, nothing to keep
        if body == sent and (not body or now - at < 86400):
            return
        if sent and body and now - at < 30 and sent.get("live") == body.get("live"):
            return  # the service takes one every 30 s; the next tick sends it
        try:
            self._me("PUT", "/chat", body)
        except TooSoon:
            return
        except AccountError as exc:
            log.info("account: chat names not sent (%s)", type(exc).__name__)
            return
        self._chat_sent = (body, now)
        log.info("account: chat names %s", "sent" if body else "removed")

    def phone_code(self, code: str = "") -> dict:
        """A one-time code for the phone: {id, code, link, expires_at}. Show link as a QR and code as text. Raises
        CodeNeeded when two-step asks for the six digits. Never log the code or the link."""
        answer = self._me("POST", "/phone-code", {"code": code.strip().replace(" ", "")} if code else {})
        log.info("account: phone code made")
        return {key: answer.get(key) for key in ("id", "code", "link", "expires_at")}

    def phone_code_state(self, code_id: str) -> dict:
        """{state: waiting | asking | allowed | denied | ran_out | used, kind}. Ask every 2 s while on screen."""
        answer = self._me("GET", f"/phone-code/{_safe_id(code_id)}")
        return {"state": str(answer.get("state") or "used"), "kind": str(answer.get("kind") or "")}

    def phone_allow(self, code_id: str) -> None:
        self._me("POST", f"/phone-code/{_safe_id(code_id)}/allow", {})
        log.info("account: phone allowed")
        self._reread()

    def phone_deny(self, code_id: str) -> None:
        self._me("POST", f"/phone-code/{_safe_id(code_id)}/deny", {})
        log.info("account: phone denied")

    # Profile and sign-ins -------------------------------------------------------------------------------

    def link(self, service: str, code: str = "") -> dict:
        note = self._identity(service)
        answer = self._me("POST", "/links", {"identity": note["identity"], **({"code": code} if code else {})})
        log.info("account: linked %s", service)  # (Dew, build 15) a link that worked said nothing
        self._note = None
        self.changed()
        return answer

    def unlink(self, link_id: str, code: str = "") -> dict:
        answer = self._me("DELETE", f"/links/{_safe_id(link_id)}", {"code": code} if code else {})
        self.changed()
        return answer

    def set_name(self, name: str) -> dict:
        answer = self._me("PATCH", "", {"name": " ".join(str(name).split())[:40]})
        self.changed()
        return answer

    def set_picture(self, choice: str | Path) -> dict:
        """"none", a linked sign-in's id (its picture), or a picture file to upload (squared, 256 px, PNG)."""
        if isinstance(choice, Path) or (isinstance(choice, str) and os.path.isfile(choice)):
            answer = self._me("PUT", "/picture", raw=square_png(Path(choice)), headers={"Content-Type": "image/png"})
        else:
            answer = self._me("PATCH", "", {"picture": "none" if choice == "none" else _safe_id(str(choice))})
        self.changed()
        return answer

    def picture(self) -> bytes:
        """The uploaded picture's bytes (only the signed-in account can read it)."""
        return self._me("GET", "/picture", want_bytes=True)

    # Two-step -------------------------------------------------------------------------------------------

    def two_step_setup(self) -> dict:
        return self._me("POST", "/two-step/setup", {})  # {"secret", "otpauth"}: show as a QR code and as text

    def two_step_confirm(self, code: str) -> dict:
        answer = self._me("POST", "/two-step/confirm", {"code": code.strip()})
        self._reread()
        self.changed()
        return answer  # recovery_codes: show once

    def two_step_off(self, code: str) -> dict:
        answer = self._me("POST", "/two-step/off", {"code": code.strip()})
        self._reread()
        self.changed()
        return answer

    def new_recovery_codes(self, code: str = "") -> list[str]:
        codes = list(self._me("POST", "/recovery-codes", {"code": code} if code else {}).get("recovery_codes") or [])
        self._reread()
        self.changed()
        return codes

    # Backups --------------------------------------------------------------------------------------------

    def _q(self):
        if self._settings is not None:
            return self._settings
        from PySide6.QtCore import QSettings

        return QSettings()

    def auto_backup(self) -> bool:
        value = self._q().value(AUTO_KEY, True)
        return value not in (False, "false", "0", 0)

    def set_auto_backup(self, on: bool) -> None:
        self._q().setValue(AUTO_KEY, bool(on))
        self.changed()

    def backups(self) -> list[dict]:
        """Newest first: {"id", "made", "size", "label", "blooms", "plugins"} (from the last account read)."""
        return list((self.account or {}).get("backups") or [])

    def _newest_backup(self) -> float:
        """When the last backup was made (epoch seconds): this PC's own, or the account's list (another PC, or
        before a restart: Dew, build 16 asked too early after each restart)."""
        newest = self._last_backup
        for backup in self.backups():
            try:
                made = float(backup.get("made") or 0)
            except (TypeError, ValueError):
                continue
            newest = max(newest, made / 1000 if made > 1e11 else made)
        return newest

    def something_changed(self) -> None:
        """A garden or setting was saved: a backup is due (made by tick(), after BACKUP_GAP_S at most)."""
        if not self._backup_due:
            self._backup_due = max(self._clock(), self._newest_backup() + BACKUP_GAP_S)

    def tick(self) -> None:
        """Every so often on a worker: makes the backup that's due, unless live, recording or signed out."""
        if not self._backup_due or self._clock() < self._backup_due:
            return
        if not self.auto_backup() or not self.signed_in():
            self._backup_due = 0.0
            return
        if self.busy():
            return  # waits for the stream and recording to end
        try:
            self.back_up_now()
        except TooSoon as exc:  # waiting, not trouble: no dot, no "Didn't Work"
            self._backup_due = max(exc.next_at, self._clock() + 30)
        except AccountError as exc:
            self.problem = str(exc)
            self._backup_due = self._clock() + BACKUP_GAP_S
            self.changed()

    def back_up_now(self) -> dict:
        if not self._lock.acquire(blocking=False):
            raise AccountError("A backup is already being made.")
        try:
            now = self._clock()
            newest = self._newest_backup()
            if newest and now < newest + BACKUP_GAP_S:  # known too early: no call, and nothing went wrong
                log.info("account: backup waits until %d s from now (10 minutes apart)", newest + BACKUP_GAP_S - now)
                raise TooSoon(newest + BACKUP_GAP_S, now - newest)
            data, counts = make_backup(self._config_dir(), self._q())
            if len(data) > BACKUP_MAX:
                raise AccountError("Your settings are too big for a backup (over 256 KB).")
            try:
                self._room_for(counts["garden"])
                answer = self._me("PUT", "/backups", raw=data, headers={
                    "Content-Type": "application/gzip", "x-backup-label": GARDEN_LABEL + counts["garden"][:30],
                    "x-backup-blooms": str(counts["blooms"]), "x-backup-plugins": str(counts["plugins"])})
            except AccountError as exc:
                if str(exc) != WORDS["too_soon"]:
                    raise
                self._reread()  # the service knows a newer one (this PC's clock, or another PC): learn when
                newest = max(self._newest_backup(), now - BACKUP_GAP_S + 60)
                raise TooSoon(newest + BACKUP_GAP_S, max(0.0, now - newest)) from None
        finally:
            self._lock.release()
        self._backup_due = 0.0
        self._last_backup = self._clock()
        self._q().setValue(MADE_KEY, VERSION)
        self.problem = ""
        log.info("account: backed up (%d KB, %d blooms, %d plugin files)", len(data) // 1024, counts["blooms"],
                 counts["plugins"])
        try:
            self._me("GET")
        except AccountError:
            pass
        self.changed()
        return answer

    def _room_for(self, garden: str) -> None:
        """(Dew) the service keeps the last 3: with all 3 used, this garden's older backup makes room, so the open
        garden's backups never push out another garden's (Main's stays while a test garden is backed up)."""
        kept = self.backups()
        if len(kept) < 3:
            return
        label = GARDEN_LABEL + garden[:30]
        same = [b for b in kept if b.get("label") == label]
        if not same:
            return  # a garden not backed up yet: the service replaces the oldest
        oldest = min(same, key=lambda b: float(b.get("made") or 0))
        self._me("DELETE", f"/backups/{_safe_id(str(oldest.get('id') or ''))}")
        log.info("account: an older backup of the same garden made room")

    def restore(self, backup_id: str) -> Path:
        """Put a backup in place (worker). This computer's own copy is saved first; returns its folder. The
        gardens and settings are read at the next start, so the screen offers a restart."""
        if self.busy():
            raise AccountError("Stop the stream and recording first.")
        data = self._me("GET", f"/backups/{_safe_id(backup_id)}", want_bytes=True)
        kept = put_backup(data, self._config_dir(), self._q(), self._clock())
        log.info("account: backup restored, the copy from before is kept")
        self.changed()
        return kept

    def delete_backup(self, backup_id: str) -> dict:
        answer = self._me("DELETE", f"/backups/{_safe_id(backup_id)}")
        self.changed()
        return answer

    # Your data ------------------------------------------------------------------------------------------

    def download_my_data(self, path: Path) -> Path:
        answer = self._me("GET", "/export")
        Path(path).write_text(json.dumps(answer, indent=2), encoding="utf-8")
        return Path(path)

    def delete_account(self, code: str = "", wait: bool = False) -> float:
        """Delete now (a code when two-step is on, or a sign-in under 15 minutes old). wait=True, after SignInAgain
        with can_wait: start a delete that runs in 24 hours instead, and return when (epoch s); 0 = deleted now."""
        body: dict[str, Any] = {"code": code} if code else {}
        if wait:
            body["confirm"] = "DELETE"
        answer = self._me("DELETE", "", body)
        when = float(answer.get("deleting_at") or 0) if isinstance(answer, dict) else 0.0
        if when:
            log.info("account: delete starts in 24 hours")
            self._reread()
            return when
        log.info("account: deleted")
        self.sign_out()
        return 0.0

    def keep_account(self) -> dict:
        """Stop a delete that is waiting its 24 hours."""
        answer = self._me("POST", "/keep", {})
        log.info("account: delete stopped")
        return answer

    def _config_dir(self) -> Path:
        if self._config is not None:
            return self._config
        from sprigcast.app.main import config_dir

        return config_dir()


def _safe_id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(value)):
        raise AccountError("That isn't one of your account's.")
    return str(value)


def device_kind() -> str:
    """This computer's kind for the device list: windows, mac or linux (never its name or model)."""
    if sys.platform.startswith("win"):
        return "windows"
    return "mac" if sys.platform == "darwin" else "linux"


def _computer_name() -> str:
    import platform

    return (platform.node() or "This computer")[:40]


# What a backup holds ------------------------------------------------------------------------------------


def _link(value: str) -> str:
    """A link with no secret left in it: stream addresses go, so do secret-named ?query parts, and a link whose
    path holds a made-up id (a Streamlabs alert box, an overlay's own token) goes whole: pasted again after a
    restore, as a key would be."""
    import urllib.parse

    text = value.strip()
    if text.lower().startswith(STREAM_LINKS):
        return ""
    try:
        parts = urllib.parse.urlsplit(text)
    except ValueError:
        return ""
    if any(_MADE_PART.match(part) for part in parts.path.split("/")) or "@" in parts.netloc:
        return ""
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if not _SECRET_PARAM.search(k) and not _MADE_PART.match(v)]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), ""))


def _scrub(value: Any) -> Any:
    """Any field named like a secret is taken out, at every depth, and so is any secret inside a link. A stream
    destination keeps none of its address (server) or key."""
    if isinstance(value, dict):
        out = {k: _scrub(v) for k, v in value.items()
               if not (isinstance(k, str) and (_SECRET.search(k) or k in LEFT_OUT_KEYS))}
        if "key_ref" in value or value.get("type") == "stream":
            out.pop("server", None)
        return out
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, str) and "://" in value:
        return _link(value)
    return value


def _options(settings) -> dict:
    from sprigcast.app import settings_file

    options = {}
    for key in settings.allKeys():
        if (settings_file._travels(key) or key.startswith(LOOK_GROUP)) and not _SECRET.search(key):
            value = settings.value(key)
            if isinstance(value, (str, int, float, bool)) or value is None:
                options[key] = value
    return options


# (Dew, user's build 14 backup, 2026-12-31) version 1 read only gardens/*.json: the first garden (Main) lives in
# scenes.json beside that folder, and the folder also holds old copies (.bak, .before-...). Version 2 follows
# gardens.json, the list of gardens and paths: every garden wherever its file is, the list itself (names), and each
# path's output settings (scrubbed: no stream address or key), and nothing the list doesn't name.
SHELF_INDEX = "gardens.json"


def _shelf_name(rel: Any) -> bool:
    """A file a backup may hold or write: the list, the first garden, or one file in gardens/ or paths/."""
    if not isinstance(rel, str):
        return False
    if rel in (SHELF_INDEX, "scenes.json"):
        return True
    folder, _, name = rel.partition("/")
    return folder in ("gardens", "paths") and _plain_file(name, ".json")


def _shelf_files(config: Path) -> tuple[list[str], list[str]]:
    """(garden files, path files) the list names, relative to the config folder, that exist."""
    from sprigcast.core import gardens as shelf

    try:
        index = json.loads((config / SHELF_INDEX).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        index = {}
    index = index if isinstance(index, dict) else {}

    def named(kind: str) -> list[str]:
        files = [str(e.get("file") or "") for e in index.get(kind) or [] if isinstance(e, dict)]
        return [f for f in dict.fromkeys(files) if _shelf_name(f) and f != SHELF_INDEX and (config / f).is_file()
                and not shelf._spare(f.rpartition("/")[2])]

    found_gardens, found_paths = named("gardens"), named("paths")
    if not index:  # no list yet (a first run): the first garden and the folder's own, as Shelf would find them
        found_gardens = [f for f in [shelf.FIRST_GARDEN_FILE] + [f"gardens/{file.name}" for file in
                         sorted((config / "gardens").glob("*.json"))] if (config / f).is_file()
                         and not shelf._spare(f.rpartition("/")[2])]
    return found_gardens, found_paths


def _index(config: Path) -> dict:
    try:
        index = json.loads((config / SHELF_INDEX).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return index if isinstance(index, dict) else {}


def _open_garden(config: Path) -> dict:
    """The garden in use, as the list names it: {"id", "name", "file"} (Main in scenes.json when there's no list)."""
    from sprigcast.core import gardens as shelf

    index = _index(config)
    entries = [e for e in index.get("gardens") or [] if isinstance(e, dict) and _shelf_name(e.get("file"))]
    found = next((e for e in entries if e.get("id") == index.get("garden")), entries[0] if entries else None)
    if found is None:  # no list yet: the first garden Shelf would open
        first, _ = _shelf_files(config) if not index else ([], [])
        rel = first[0] if first else shelf.FIRST_GARDEN_FILE
        name = shelf.DEFAULT_GARDEN if rel == shelf.FIRST_GARDEN_FILE else Path(rel).stem
        return {"id": "garden-1" if rel == shelf.FIRST_GARDEN_FILE else Path(rel).stem, "name": name, "file": rel}
    return {"id": str(found.get("id") or ""), "name": str(found.get("name") or ""), "file": str(found["file"])}


def make_backup(config: Path, settings) -> tuple[bytes, dict]:
    """(user 2026-12-31: "back up for the current garden not all the gardens") the open garden, the paths (stream
    and recording settings) and the app and plugin settings. Other gardens stay out, and a restore leaves them be."""
    files, plugins = {}, {}
    garden = _open_garden(config)
    _, path_files = _shelf_files(config)
    for rel in [garden["file"]] + path_files:
        try:
            files[rel] = _scrub(json.loads((config / rel).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            log.info("account: %s couldn't be read for the backup", rel)
    paths = [e for e in _index(config).get("paths") or [] if isinstance(e, dict) and e.get("file") in files]
    for name in SETTINGS_FILES:
        file = config / "plugins-data" / name
        if file.is_file():
            try:
                plugins[name] = _scrub(json.loads(file.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                log.info("account: a plugin settings file couldn't be read for the backup")
    held = files.get(garden["file"])
    blooms = len(held.get("scenes") or []) if isinstance(held, dict) else 0
    body = {"format": FORMAT, "version": VERSION, "garden": garden, "paths": paths, "files": files,
            "plugins": plugins, "options": _options(settings)}
    data = gzip.compress(json.dumps(body, separators=(",", ":")).encode(), mtime=0)
    return data, {"blooms": blooms, "plugins": len(plugins), "gardens": 1 if held is not None else 0,
                  "garden": garden["name"]}


def _put_one_garden(body: dict, config: Path) -> None:
    """Version 3: the backup's garden goes back in its own place (the same garden by id, else by name, else a new
    one), and becomes the open one; every other garden and the rest of the list stay as they are. Paths are put back
    and added to the list; paths only this PC has stay."""
    from sprigcast.core import gardens as shelf

    index = _index(config)
    index.setdefault("gardens", [])
    index.setdefault("paths", [])
    garden = body.get("garden") if isinstance(body.get("garden"), dict) else {}
    files = body.get("files") or {}
    saved = files.get(garden.get("file"))
    if isinstance(saved, dict) and _shelf_name(garden.get("file")) and garden.get("file") != SHELF_INDEX:
        entries = [e for e in index["gardens"] if isinstance(e, dict)]
        name = " ".join(str(garden.get("name") or shelf.DEFAULT_GARDEN).split())[:shelf.NAME_MAX]
        mine = next((e for e in entries if e.get("id") == garden.get("id")), None) or \
            next((e for e in entries if str(e.get("name") or "").casefold() == name.casefold()), None)
        if mine is None:
            taken = {str(e.get("file")) for e in entries}
            rel = str(garden["file"])
            if rel in taken or (config / rel).exists():  # that file is another garden's here: a file of its own
                n = 2
                while f"gardens/restored-{n}.json" in taken or (config / f"gardens/restored-{n}.json").exists():
                    n += 1
                rel = f"gardens/restored-{n}.json"
            ids = {str(e.get("id")) for e in entries}
            new_id = str(garden.get("id") or "garden-restored")
            while new_id in ids:
                new_id += "-2"
            mine = {"id": new_id, "name": name, "file": rel}
            index["gardens"].append(mine)
        (config / mine["file"]).parent.mkdir(parents=True, exist_ok=True)
        _write(config / mine["file"], saved)
        index["garden"] = mine["id"]
    known = {str(e.get("file")) for e in index["paths"] if isinstance(e, dict)}
    for entry in body.get("paths") or []:
        rel = entry.get("file") if isinstance(entry, dict) else None
        if isinstance(files.get(rel), dict) and isinstance(rel, str) and rel.startswith("paths/") and _shelf_name(rel):
            (config / rel).parent.mkdir(parents=True, exist_ok=True)
            _write(config / rel, files[rel])
            if rel not in known:
                index["paths"].append({"id": str(entry.get("id") or rel), "name": str(entry.get("name") or "Path")[:40],
                                       "file": rel})
    _write(config / SHELF_INDEX, index)


def put_backup(data: bytes, config: Path, settings, now: float) -> Path:
    try:
        body = json.loads(gzip.decompress(data))
    except (OSError, ValueError, EOFError) as exc:
        raise AccountError("That backup couldn't be read.") from exc
    if not isinstance(body, dict) or body.get("format") != FORMAT:
        raise AccountError("That isn't a SprigCast backup.")
    if body.get("version") == 1:  # (build 14) it left out the Main garden: never put it in place as if it were whole
        raise AccountError("This backup is from an older version and misses some gardens. Back up again, then "
                           "restore the new one.")
    stamp = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now))
    kept = config / "account-restores" / f"before-{stamp}"
    (kept / "gardens").mkdir(parents=True, exist_ok=True)
    (kept / "plugins-data").mkdir(parents=True, exist_ok=True)
    gardens_dir, plugins_dir = config / "gardens", config / "plugins-data"
    for file in gardens_dir.glob("*.json"):
        (kept / "gardens" / file.name).write_bytes(file.read_bytes())
    for rel in [SHELF_INDEX, "scenes.json"] + [f"paths/{f.name}" for f in (config / "paths").glob("*.json")]:
        if (config / rel).is_file():
            (kept / rel).parent.mkdir(parents=True, exist_ok=True)
            (kept / rel).write_bytes((config / rel).read_bytes())
    for name in SETTINGS_FILES:
        if (plugins_dir / name).is_file():
            (kept / "plugins-data" / name).write_bytes((plugins_dir / name).read_bytes())
    (kept / "options.json").write_text(json.dumps(_options(settings), indent=1), encoding="utf-8")
    gardens_dir.mkdir(parents=True, exist_ok=True)
    plugins_dir.mkdir(parents=True, exist_ok=True)
    if body.get("version") == 2:  # every garden and the whole list, as it was then
        for rel, saved in (body.get("files") or {}).items():
            if _shelf_name(rel) and isinstance(saved, dict):
                (config / rel).parent.mkdir(parents=True, exist_ok=True)
                _write(config / rel, saved)
    else:
        _put_one_garden(body, config)
    for name, saved in (body.get("plugins") or {}).items():
        if name in SETTINGS_FILES and isinstance(saved, dict):
            here = plugins_dir / name
            try:  # secrets were never in the backup: keep this computer's own
                mine = json.loads(here.read_text(encoding="utf-8")) if here.is_file() else {}
            except (OSError, ValueError):
                mine = {}
            _write(here, {**{k: v for k, v in mine.items() if _SECRET.search(k) or k in LEFT_OUT_KEYS}, **saved}
                   if isinstance(mine, dict) else saved)
    from sprigcast.app import settings_file

    for key, value in (body.get("options") or {}).items():
        if isinstance(key, str) and (settings_file._travels(key) or key.startswith(LOOK_GROUP)) \
                and not _SECRET.search(key):
            settings.setValue(key, value)
    return kept


def _xor(data: bytes, pad: bytes) -> bytes:
    return (int.from_bytes(data, "big") ^ int.from_bytes(pad, "big")).to_bytes(len(data), "big") if data else b""


def _stream(key: bytes, nonce: bytes, size: int) -> bytes:
    out = bytearray()
    block = 0
    while len(out) < size:
        out += hmac.new(key, nonce + block.to_bytes(8, "big"), hashlib.sha256).digest()
        block += 1
    return bytes(out[:size])


def _seal(key: bytes, data: bytes) -> bytes:
    """Encrypt-then-MAC with the standard library only (no AES on every platform): HMAC-SHA256 as the keystream
    (counter mode) and as the tag, with their own keys made from `key`."""
    enc, mac = (hmac.new(key, label, hashlib.sha256).digest() for label in (b"seen-enc", b"seen-mac"))
    nonce = os.urandom(16)
    body = _xor(data, _stream(enc, nonce, len(data)))
    return b"SCS1" + nonce + body + hmac.new(mac, b"SCS1" + nonce + body, hashlib.sha256).digest()


def _open_sealed(key: bytes, sealed: bytes) -> bytes | None:
    if len(sealed) < 4 + 16 + 32 or not sealed.startswith(b"SCS1"):
        return None
    enc, mac = (hmac.new(key, label, hashlib.sha256).digest() for label in (b"seen-enc", b"seen-mac"))
    nonce, body, tag = sealed[4:20], sealed[20:-32], sealed[-32:]
    if not hmac.compare_digest(tag, hmac.new(mac, sealed[:-32], hashlib.sha256).digest()):
        return None
    return _xor(body, _stream(enc, nonce, len(body)))


def _plain_file(name: Any, ending: str) -> bool:
    return isinstance(name, str) and bool(re.fullmatch(r"[^/\\:]{1,120}", name)) and name.endswith(ending) \
        and name not in (".", "..") and not name.startswith(".")


def _write(path: Path, value: Any) -> None:
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(value, indent=1), encoding="utf-8")
    os.replace(part, path)


def square_png(path: Path) -> bytes:
    """The picture cut to a square from its middle, at most 256 px, as a PNG with nothing else in it."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage

    image = QImage(str(path))
    if image.isNull():
        raise AccountError("That picture couldn't be opened.")
    side = min(image.width(), image.height())
    image = image.copy((image.width() - side) // 2, (image.height() - side) // 2, side, side)
    if side > PICTURE_PX:
        image = image.scaled(PICTURE_PX, PICTURE_PX, Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    clean = QImage(image.size(), QImage.Format.Format_ARGB32)  # a fresh image: no text keys carried over
    clean.fill(0)
    from PySide6.QtGui import QPainter

    painter = QPainter(clean)
    painter.drawImage(0, 0, image)
    painter.end()
    out = QByteArray()
    buffer = QBuffer(out)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    clean.save(buffer, "PNG")
    data = bytes(out.data())
    if len(data) > 100 * 1024:
        raise AccountError("That picture is too big, even made smaller.")
    return data


_ONE: dict[str, Account] = {}


def one() -> Account:
    if "it" not in _ONE:
        _ONE["it"] = Account()
    return _ONE["it"]


__all__ = ["Account", "AccountError", "CodeNeeded", "NeedsSignIn", "NoAccount", "SignInAgain", "SignedOut", "one"]
