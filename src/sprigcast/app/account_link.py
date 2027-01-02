"""The optional SprigCast account, as the app's screens see it (user 2026-12-30: a backup of your setup, signed in
with a platform you already use).

The client is sprigcast.account (Root, PR 3047): account.one(), whose calls talk to the service and block. This
layer is what the screens use: state() in the screens' words, every call run on a worker while the window keeps
drawing (work()), and the client's errors turned into the steps the screens show. A build without the client
(available() False) hides every account screen.

No widgets here: the screens hear changes through `listen`.
"""

from __future__ import annotations

import hashlib
import logging
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# The sign-ins an account can open with, in the Sign In pop-up's order (Petal ACCOUNT-SPEC).
SERVICES = ("twitch", "kick", "youtube", "tiktok", "discord")
NAMES = {"twitch": "Twitch", "kick": "Kick", "youtube": "YouTube", "tiktok": "TikTok", "discord": "Discord"}
SIGN_IN_NAMES = {**NAMES, "youtube": "YouTube (Google)"}  # Google's sign-in is YouTube's own

# What the account keeps online and what never leaves this PC (Cedar's privacy wording).
KEPT_ONLINE = ("Name and Picture", "Linked Sign-Ins", "Garden Backups", "Date You Joined")  # (Petal 01-01: beside Phone Backup)
# (Petal ACCOUNT-SPEC part 3) shown once the service keeps phones' sessions: their backup and each device's last day
PHONE_KEPT = ("Phone Backup", "Devices and Last Use")
# (Myrtle 01-01) a device is named by its kind only: no model, no device name is kept
KINDS = {"android": "Android Phone", "iphone": "iPhone", "ipad": "iPad", "windows": "Windows PC", "mac": "Mac",
         "linux": "Linux PC"}
# (Myrtle, Cypress's free-plan review) the code's state is asked only while it's on screen: every 2 s for its first
# 30 s, then every 4 s, and never after allowed, denied, ran out or used
PHONE_POLL_MS = 2000
PHONE_POLL_FAST_S = 30
PHONE_POLL_SLOW_MS = 4000
TWO_STEP_KEPT = "Two-Step Setup"  # in Kept Online while two-step is on
STAYS_HERE = ("Stream Keys", "Channel Sign-Ins", "Media Files", "Chat Logs")
PRIVACY_URL = "https://sprigcast.slothbloom.com/privacy#account"

_listeners: list[Callable[[], None]] = []
_fake: dict[str, Any] | None = None  # (tests and picture tools) a state to show instead of the client's
_faked = False
_pictures: dict[str, str] = {}
_signed_in_at = {"at": 0.0}  # (part 3b) when this run last signed in: Delete goes at once only under 15 minutes
FRESH_SIGN_IN_S = 14 * 60  # (the service's 15 minutes, less a minute for the clocks and the way there)
REREAD_EVERY_S = 6 * 3600  # (Petal part 3b) the account read again every 6 hours, and on coming back to the front,
REREAD_LEAST_S = 15 * 60  # at most once every 15 minutes, so a delete started on a phone shows in time  # a picture's address or upload version -> the file it was saved to


class NotReady(RuntimeError):
    """This build has no account client."""


class CodeNeeded(RuntimeError):
    """Two-step sign-in is on (or a careful action needs it): ask for the 6-digit code or a recovery code."""


class WrongCode(RuntimeError):
    """The code given didn't work."""


class TooSoon(RuntimeError):
    """(Dew, build 16) A backup was made in the last 10 minutes: not a failure. next_at, ago: seconds."""

    def __init__(self, next_at: float, ago: float):
        super().__init__("too soon")
        self.next_at, self.ago = next_at, ago


class SignInAgain(RuntimeError):
    """(Myrtle, part 3b) a careful action needs a sign-in in the last 15 minutes. can_wait: Delete Account can start
    a delete that runs in 24 hours instead (delete_account(wait=True))."""

    def __init__(self, can_wait: bool = False):
        super().__init__("sign in again")
        self.can_wait = can_wait


class NeedsSignIn(RuntimeError):
    """No kept sign-in for that platform: its own sign-in first, then the same call again."""

    def __init__(self, service: str):
        super().__init__(service)
        self.service = service


class NoAccount(RuntimeError):
    """The sign-in used opens no account yet: ask first (13 or older), then finish_sign_in(create=True). name/picture:
    what that sign-in calls itself, for the Make an Account? pop-up."""

    def __init__(self, service: str, name: str = "", picture: str | None = None):
        super().__init__("no_account")
        self.service, self.name, self.picture = service, name, picture


def _client():
    try:
        from sprigcast import account
    except ImportError:
        return None
    return account if hasattr(account, "one") else None


def available() -> bool:
    """Whether this build can sign in to an account at all."""
    return _faked or _client() is not None


def one():
    client = _client()
    if client is None:
        raise NotReady("SprigCast accounts aren't in this build yet.")
    return client.one()


def fake(state: dict[str, Any] | None) -> None:
    """(tests and picture tools) show this state, as if signed in; None: signed out."""
    global _fake, _faked
    _faked = True
    _fake = None if state is None else dict(state)
    _changed()


def state() -> dict[str, Any] | None:
    """None when signed out. Signed in: name, picture (a file or None), picture_from (a service, "upload" or None),
    linked [{"service", "name", "picture", "id"}], last_backup (epoch seconds or None), auto_backup, trouble
    (None, "backup_failed" or "expired"), two_step, recovery_codes_left (None: never made)."""
    if _faked:
        return _fake
    if _client() is None:
        return None
    real = one().state()
    if not real.get("signed_in"):
        return None
    loaded = bool(real.get("account"))
    seen = real.get("account") or real.get("seen") or {}  # not read yet: the last one seen on this PC, at once
    links = [{"service": str(link.get("place") or ""), "name": str(link.get("name") or ""),
              "picture": _picture_file(link.get("picture")), "id": str(link.get("id") or "")}
             for link in seen.get("links") or ()]
    shown = seen.get("picture") or {}
    kind = shown.get("kind")
    picture_from = None
    picture = None
    if kind == "link":
        source = next((link for link in links if link["id"] == shown.get("from")), None)
        picture_from = source["service"] if source else None
        picture = source["picture"] if source else _picture_file(shown.get("url"))
    elif kind == "upload":
        picture_from = "upload"
        picture = _pictures.get(f"upload:{shown.get('ver')}")
    if picture is None and kind != "none":  # not read or not fetched yet (the first seconds after a start): the
        picture = _seen_picture(real.get("seen_picture") or b"")  # picture last shown, until the real one comes
    backups_seen = backups()
    return {"loaded": loaded, "load_failed": bool(_reading.get("failed")) and not loaded, "seen": bool(seen),
            "name": str(seen.get("name") or ""), "picture": picture, "picture_from": picture_from, "linked": links,
            "last_backup": backups_seen[0]["at"] if backups_seen else None, "auto_backup": bool(real.get("auto_backup")),
            "trouble": "backup_failed" if real.get("problem") else None, "two_step": bool(seen.get("two_step")),
            "recovery_codes_left": seen.get("recovery_codes_left") if seen.get("two_step") else None,
            "devices": _devices(seen.get("devices")) if phones_offered() else None,
            "deleting_at": _deleting(seen.get("deleting_at")),
            "signed_in_at": float(seen.get("signed_in_at") or 0)}


_deleting_seen: dict[str, float] = {"at": 0.0}


def _deleting(found: Any) -> float:
    """(part 3b) when a delete that waits its 24 hours runs (epoch s), or 0. Logged once, when the app first sees it."""
    try:
        at = float(found or 0)
    except (TypeError, ValueError):
        at = 0.0
    if at and at != _deleting_seen["at"]:
        log.info("account: this account is waiting to be deleted (at %s, this PC's time)",
                 time.strftime("%Y-%m-%d %H:%M", time.localtime(at)))
    _deleting_seen["at"] = at
    return at


def _devices(found: Any) -> list[dict[str, Any]] | None:
    """(Myrtle 01-01) [{"id", "kind", "last_used" (the UTC day's start, epoch s), "this"}]; None: not kept yet."""
    if not isinstance(found, list):
        return None
    return [{"id": str(item.get("id") or ""), "kind": str(item.get("kind") or "unknown"),
             "last_used": float(item.get("last_used") or 0), "this": bool(item.get("this"))}
            for item in found if isinstance(item, dict)]


def phones_offered() -> bool:
    """Whether the service can sign in a phone and list devices (Devices card and its pop-up hidden until then)."""
    if _faked:
        return bool((_fake or {}).get("devices") is not None)
    client = _client()
    if client is None:
        return False
    return all(hasattr(type(one()), name) for name in ("devices", "phone_code", "phone_code_state", "phone_allow",
                                                         "phone_deny", "sign_out_device"))


_reading: dict[str, Any] = {}  # {"thread": the read under way, "failed": the last one didn't answer}


def load_in_background() -> None:
    """(user's build 14 try, 2026-12-31) Settings > Account opened before the account was read showed a blank name,
    every sign-in as Link and two-step off, all of it pressable. The page shows "Loading" instead and calls this:
    one read on a worker (none while one is under way); the page fills when it answers."""
    if _faked or _client() is None:
        return
    client = one()
    if not client.signed_in() or client.state().get("account"):
        return
    running = _reading.get("thread")
    if running is not None and running.is_alive():
        return

    def read() -> None:
        try:
            client.refresh()
            _reading["failed"] = False
            fetch_pictures()
        except Exception:  # noqa: BLE001 (offline: the page offers Try Again)
            log.info("account: couldn't read the account", exc_info=True)
            _reading["failed"] = True
            _changed()

    _reading["failed"] = False
    _reading["thread"] = threading.Thread(target=read, name="account read", daemon=True)
    _reading["thread"].start()


def _picture_file(address: Any) -> str | None:
    """A linked sign-in's picture, once fetched (fetch_pictures, on a worker): its file."""
    return _pictures.get(str(address)) if address else None


def fetch_pictures() -> None:
    """(worker) Save the account's pictures to files the screens can show: the linked sign-ins' and an upload."""
    if _faked or _client() is None:
        return
    seen = (one().state().get("account") or {})
    import urllib.error
    import urllib.request

    before = dict(_pictures)
    folder = Path(tempfile.gettempdir()) / "sprigcast-account"
    folder.mkdir(exist_ok=True)
    from sprigcast.output.oauth_loopback import HEADERS

    for link in seen.get("links") or ():
        address = str(link.get("picture") or "")
        if address.startswith("https://") and address not in _pictures:
            place = str(link.get("place") or "?")
            try:
                # (Dew, build 15) Discord's picture didn't come: its CDN turns away Python's own User-Agent
                ask = urllib.request.Request(address, headers={"User-Agent": HEADERS["User-Agent"]})
                with urllib.request.urlopen(ask, timeout=10) as answer:  # noqa: S310 (https only)
                    data = answer.read(200_000)
                # named by its address, not its place in the list: a new link moved the others onto each other's files
                path = folder / f"link-{hashlib.sha256(address.encode()).hexdigest()[:16]}.img"
                path.write_bytes(data)
                _pictures[address] = str(path)
            except urllib.error.HTTPError as exc:
                log.info("account: %s's picture didn't come (%d)", place, exc.code)
            except OSError as exc:
                log.info("account: %s's picture didn't come (%s)", place, type(exc).__name__)
    shown = seen.get("picture") or {}
    if shown.get("kind") == "upload" and f"upload:{shown.get('ver')}" not in _pictures:
        try:
            path = folder / "upload.png"
            path.write_bytes(one().picture())
            _pictures[f"upload:{shown.get('ver')}"] = str(path)
        except Exception:  # noqa: BLE001
            log.info("account: the uploaded picture didn't come", exc_info=True)
    _keep_shown()
    if _pictures != before:  # (user's build 14 try, 2026-12-31) the top bar stayed on the sloth: tell the screens
        _changed()


# (user's build 14 try, 2026-12-31) after a restart the top bar showed the sloth, and the page was blank until the
# account was read. The client keeps the last account seen and its picture on this PC (sealed); they show at once.
def _keep_shown() -> None:
    """Keep the picture the account shows now for the next start (b"" when it shows none)."""
    if _faked or _client() is None:
        return
    client = one()
    real = client.state()
    seen = real.get("account") or {}
    if not seen:
        return
    picture = (state() or {}).get("picture")
    try:
        if picture and Path(picture).is_file():
            client.remember(picture=Path(picture).read_bytes())
        elif (seen.get("picture") or {}).get("kind") in (None, "none"):
            client.remember(picture=b"")
    except OSError:
        log.info("account: the picture couldn't be kept for the next start")


def _seen_picture(data: bytes) -> str | None:
    """The kept picture as a file the screens can show (the same place fetched pictures go)."""
    if not data:
        return None
    key = "seen:" + hashlib.sha256(data).hexdigest()[:16]
    if key not in _pictures:
        try:
            folder = Path(tempfile.gettempdir()) / "sprigcast-account"
            folder.mkdir(exist_ok=True)
            path = folder / "seen.img"
            path.write_bytes(data)
            _pictures[key] = str(path)
        except OSError:
            return None
    return _pictures[key]


def signed_in() -> bool:
    return state() is not None


def listen(callback: Callable[[], None]) -> Callable[[], None]:
    """Call `callback` after every change (on any thread: the screens move it to theirs); returns its stop."""
    _listeners.append(callback)
    _hook()
    return lambda: _listeners.remove(callback) if callback in _listeners else None


def _hook() -> None:
    if _faked or _client() is None:
        return
    account = one()
    if getattr(account, "changed", None) is not _changed:
        account.changed = _changed


def _changed() -> None:
    for callback in list(_listeners):
        try:
            callback()
        except Exception:  # noqa: BLE001
            log.debug("account: a screen couldn't hear a change", exc_info=True)


# Running a call ---------------------------------------------------------------------------------------------

def work(call: Callable[[], Any]) -> Any:
    """Run a call that talks to the service on a worker; the window keeps drawing until it answers. Its result,
    or its error raised here in the screens' words."""
    from PySide6.QtCore import QCoreApplication, QEventLoop, QMetaObject, Qt

    box: dict[str, Any] = {}
    loop = QEventLoop() if QCoreApplication.instance() is not None else None

    def run() -> None:
        try:
            box["value"] = call()
        except BaseException as exc:  # noqa: BLE001
            box["error"] = exc
        finally:
            if loop is not None:  # (Qt) quit() posted to the window's thread, where the loop runs
                QMetaObject.invokeMethod(loop, "quit", Qt.ConnectionType.QueuedConnection)

    worker = threading.Thread(target=run, name="account call", daemon=True)
    worker.start()
    if loop is not None:
        # Like a pop-up's own exec(): the window keeps drawing, but no click or key reaches it until the call answers
        loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
    worker.join()
    if "error" in box:
        raise _ours(box["error"])
    return box.get("value")


def _ours(exc: BaseException) -> BaseException:
    client = _client()
    if client is None or not isinstance(exc, client.AccountError):
        return exc
    if isinstance(exc, client.NeedsSignIn):
        return NeedsSignIn(exc.service)
    if hasattr(client, "TooSoon") and isinstance(exc, client.TooSoon):
        return TooSoon(exc.next_at, exc.ago)
    if isinstance(exc, client.SignInAgain) and getattr(exc, "can_wait", False):
        return SignInAgain(True)
    if isinstance(exc, (client.CodeNeeded, client.SignInAgain)):
        return CodeNeeded(str(exc))
    if isinstance(exc, client.NoAccount):
        return NoAccount("")
    if str(exc) == client.WORDS.get("wrong_code"):
        return WrongCode(str(exc))
    return exc


def say(exc: BaseException) -> str:
    """The client's own words for a refusal (they never hold a token), or one plain sentence."""
    if isinstance(exc, NotReady):
        return "SprigCast accounts aren't ready in this version yet."
    if isinstance(exc, TooSoon):
        from sprigcast.core.lang import tr

        minutes = max(1, round(exc.ago / 60))
        at = time.strftime("%I:%M %p", time.localtime(exc.next_at)).lstrip("0")
        return tr("Already backed up {n} min ago. The next backup can be made at {time}.", n=minutes, time=at)
    if isinstance(exc, NeedsSignIn):
        from sprigcast.core.lang import tr

        return tr("Sign in with {name} first.", name=NAMES.get(exc.service, exc.service))
    if isinstance(exc, (CodeNeeded, WrongCode)) and str(exc):
        return str(exc)  # (build 14) these said "Check your connection", which wasn't the problem
    client = _client()
    if client is not None and isinstance(exc, client.AccountError) and str(exc):
        import re

        said = re.fullmatch(r"SprigCast accounts said no \((\d+)\)\. Try again in a minute\.", str(exc))
        if said:  # (Poppy) the number goes in after the words are looked up
            from sprigcast.core.lang import tr

            return tr("SprigCast accounts said no ({status}). Try again in a minute.", status=said.group(1))
        return str(exc)
    return "That didn't work. Check your connection and try again."


def _need() -> Any:
    if _faked:
        raise NotReady("a picture tool's account")
    return one()


# The calls the screens make ---------------------------------------------------------------------------------

def finish_sign_in(service: str, code: str | None = None, create: bool = False) -> None:
    """Open the account with the platform's kept sign-in. Raises NeedsSignIn, NoAccount, CodeNeeded or WrongCode."""
    account = _need()
    try:
        work(lambda: account.sign_in(service, code=code or "", create=create))
    except NoAccount:
        note = getattr(account, "_note", None)
        name = str((note[1] if note else {}).get("name") or "")
        raise NoAccount(service, name) from None
    _signed_in_at["at"] = time.time()
    work(fetch_pictures)


def recover(code: str, service: str) -> None:
    account = _need()
    work(lambda: account.recover(code, service))
    _signed_in_at["at"] = time.time()
    work(fetch_pictures)


def refresh() -> None:
    account = _need()
    work(account.refresh)
    work(fetch_pictures)


def two_step_setup() -> dict[str, str]:
    return dict(work(_need().two_step_setup) or {})


def two_step_confirm(code: str) -> list[str]:
    account = _need()
    return list((work(lambda: account.two_step_confirm(code)) or {}).get("recovery_codes") or [])


def two_step_off(code: str) -> None:
    account = _need()
    work(lambda: account.two_step_off(code))


def new_recovery_codes(code: str | None = None) -> list[str]:
    account = _need()
    return list(work(lambda: account.new_recovery_codes(code or "")) or [])


def sign_out_everywhere() -> None:
    work(_need().sign_out_everywhere)


def sign_out() -> None:
    if _faked:
        fake(None)
        return
    one().sign_out()


def link(service: str, code: str | None = None) -> None:
    """Raises NeedsSignIn (that platform's own sign-in first) or CodeNeeded (two-step is on: the code, then again)."""
    account = _need()
    work(lambda: account.link(service, code or ""))
    work(fetch_pictures)


def unlink(service: str, code: str | None = None) -> None:
    account = _need()
    found = next((item for item in (state() or {}).get("linked") or () if item["service"] == service), None)
    if found is None:
        return
    work(lambda: account.unlink(found["id"], code or ""))


def set_name(name: str) -> None:
    account = _need()
    work(lambda: account.set_name(name))


def set_picture(picture: str | None) -> None:
    """A square PNG file (already re-encoded, so no EXIF), a linked service's name, or None for the sloth."""
    account = _need()
    if picture is None:
        choice: str | Path = "none"
    elif picture in NAMES:
        found = next((item for item in (state() or {}).get("linked") or () if item["service"] == picture), None)
        if found is None:
            return
        choice = found["id"]
    else:
        choice = Path(picture)
    work(lambda: account.set_picture(choice))
    work(fetch_pictures)


def set_auto_backup(on: bool) -> None:
    _need().set_auto_backup(on)


def back_up_now() -> None:
    work(_need().back_up_now)


def backups() -> list[dict[str, Any]]:
    """The last three, newest first: [{"id", "at" (epoch seconds), "blooms", "plugins", "garden"}]."""
    if _faked or _client() is None:
        return []
    kept = []
    for backup in one().backups()[:3]:
        made = backup.get("made") or 0
        try:
            at = float(made)
        except (TypeError, ValueError):
            at = _iso(str(made))
        label = str(backup.get("label") or "")
        prefix = getattr(_client(), "GARDEN_LABEL", "Garden: ")
        kept.append({"id": str(backup.get("id") or ""), "at": at / 1000 if at > 1e11 else at,
                     "blooms": int(backup.get("blooms") or 0), "plugins": int(backup.get("plugins") or 0),
                     # (user 12-31) a backup holds one garden: its name ("" for older ones, which hold them all)
                     "garden": label[len(prefix):] if label.startswith(prefix) else ""})
    return kept


def _iso(text: str) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return time.time()


def restore(backup_id: str) -> str:
    """Put a backup in place; the client keeps this PC's copy first and returns its folder. Read at the next start."""
    account = _need()
    return str(work(lambda: account.restore(backup_id)))


def download_my_data(path: str) -> None:
    account = _need()
    work(lambda: account.download_my_data(Path(path)))


def fresh_sign_in() -> bool:
    """Whether this PC signed in under 15 minutes ago (so Delete goes at once). The service's signed_in_at (Myrtle,
    PR 3171: when this session really signed in, kept through renewals); without it, this run's own sign-in."""
    at = float((state() or {}).get("signed_in_at") or 0) or _signed_in_at["at"]
    return time.time() - at < FRESH_SIGN_IN_S


def delete_account(code: str | None = None, wait: bool = False) -> float:
    """Delete now (0), or with wait, start a delete that runs in 24 hours and return when. Raises SignInAgain
    (can_wait) when the sign-in here is too old to delete at once."""
    if _faked:
        if wait:
            at = time.time() + 86400
            (_fake or {})["deleting_at"] = at
            _changed()
            return at
        if (_fake or {}).get("sign_in_old"):
            raise SignInAgain(True)
        fake(None)
        return 0.0
    account = _need()
    if wait:
        return float(work(lambda: account.delete_account(code or "", wait=True)) or 0)
    return float(work(lambda: account.delete_account(code or "")) or 0)


def keep_account() -> None:
    """Stop a delete that is waiting its 24 hours."""
    try:
        if _faked:
            (_fake or {})["deleting_at"] = 0
            _changed()
        else:
            account = _need()
            work(account.keep_account)
            _refresh_soon()
    except Exception:
        log.info("account: Keep My Account didn't work; the delete still waits")
        raise
    log.info("account: Keep My Account worked; the delete was stopped")


_reread = {"at": 0.0}


def reread_if_due(why: str, least: float = REREAD_LEAST_S) -> bool:
    """Read the account again on a worker if the last read was over `least` seconds ago (coming back to the front,
    and every 6 hours), so a delete started elsewhere shows in the top bar in time."""
    if _faked or _client() is None or not signed_in():
        return False
    now = time.monotonic()
    if _reread["at"] and now - _reread["at"] < least:
        return False
    _reread["at"] = now
    log.debug("account: read again (%s)", why)
    _refresh_soon()
    return True


# Signing in a phone (Petal ACCOUNT-SPEC part 3, Myrtle's calls) --------------------------------------------------
# The code and its link open the account: they never go to the log, only the step and the device's kind.

def sign_out_device(device_id: str) -> None:
    """Sign one device out at once (it can sign in again)."""
    if _faked:
        kept = [d for d in (_fake or {}).get("devices") or () if d.get("id") != device_id]
        (_fake or {})["devices"] = kept
        _changed()
        return
    account = _need()
    work(lambda: account.sign_out_device(device_id))
    log.info("account: a device was signed out (one session)")
    _refresh_soon()


def phone_code(code: str | None = None) -> dict[str, Any]:
    """A new one-time code for a phone: {"id", "code", "link", "expires_at" (epoch s)}. Raises CodeNeeded while
    two-step is on and the sign-in on this PC is over 15 minutes old (the service's rule)."""
    if _faked:
        made = dict((_fake or {}).get("phone_code") or {})
        if made.get("two_step") and not code:
            raise CodeNeeded("")
        made.setdefault("expires_at", time.time() + 300)
        log.info("account: a phone sign-in code was made (works once, %d s)", max(0, made["expires_at"] - time.time()))
        return made
    account = _need()
    made = dict(work(lambda: account.phone_code(code or "")) or {})
    log.info("account: a phone sign-in code was made (works once, %d s)",
             max(0, float(made.get("expires_at") or 0) - time.time()))
    return made


def phone_code_state(code_id: str) -> dict[str, Any]:
    """{"state": waiting|asking|allowed|denied|ran_out|used, "kind"}. Blocks: call it off the window's thread."""
    if _faked:
        return dict((_fake or {}).get("phone_state") or {"state": "waiting"})
    return dict(_need().phone_code_state(code_id) or {})


def phone_allow(code_id: str) -> dict:
    """The service's answer: {device, kind} where it names the phone (Myrtle, PR 3205), else {}."""
    said: Any = None
    if not _faked:
        account = _need()
        said = work(lambda: account.phone_allow(code_id))
    log.info("account: the phone was allowed in")
    _refresh_soon()
    return dict(said) if isinstance(said, dict) else {}


def phone_deny(code_id: str, why: str = "denied") -> None:
    """Deny the phone, or end a code nobody used (why "canceled"): the code stops working either way."""
    if not _faked:
        account = _need()
        work(lambda: account.phone_deny(code_id))
    log.info("account: the phone sign-in was %s (the code ended)", why)


def _refresh_soon() -> None:
    """Read the account again on a worker, so the Devices card shows the change."""
    if _faked or _client() is None:
        return

    def read() -> None:
        try:
            one().refresh()
        except Exception:  # noqa: BLE001 (offline: the card shows what it had)
            log.info("account: couldn't read the account after a device change", exc_info=True)
        _changed()

    threading.Thread(target=read, name="account read", daemon=True).start()
