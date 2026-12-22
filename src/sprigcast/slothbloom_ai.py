"""SlothBloom AI: Tools > AI's paid choice (user 2026-12-20: a fee only for what costs money to run). Claude, already
set up: no key and nothing to install.

A member signs in with Discord once. Their Ko-fi tier gives a role in the SprigCast Discord; the sign-in helper
(integrations/signin-helper) reads the role and hands back a pass that lasts a day. Each question goes with that pass
to ai.slothbloom.com (integrations/slothbloom-ai), which holds SlothBloom's own key, counts the month and answers.
Changing this file can't get around the fee: the service checks the pass itself.

The Discord sign-in and the pass are kept in the system's password store (entry ENTRY), never in a settings file and
never in the log. Everything here waits on the network: helper threads only.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from sprigcast.chat_ai import AIError

log = logging.getLogger(__name__)

NAME = "SlothBloom AI"
AI_URL = "https://ai.slothbloom.com"  # SPRIGCAST_AI_URL overrides it for testing
JOIN_URL = AI_URL + "/join"  # the memberships page
CLIENT_ID = "1584379315246731380"  # the "SprigCast" Discord app; public
AUTH = "https://discord.com/oauth2/authorize"
SCOPES = "identify guilds.members.read"
PORT = 51588  # Discord matches the address exactly, so it's always this one
ENTRY = "slothbloom-discord"
PASS_SPARE_S = 600  # a pass this close to running out is renewed first
SYSTEM_MAX = 4000  # characters the service takes
KEEP_BACK = 0.2  # joining in by itself stops when this share of the month's replies is left: those answer viewers

_LOCK = threading.RLock()  # one renewal at a time: Discord's refresh token works once
_KEPT: dict[str, Any] = {}  # what the password store holds, read once
_READ = [False]
MONTH: dict[str, Any] = {}  # the last {"left", "limits", "renews"} the service told us
_REST: dict[str, tuple[float, str]] = {}  # "all" or a kind -> (don't ask before, why): no pointless calls


def _ai_url() -> str:
    return (os.environ.get("SPRIGCAST_AI_URL", "").strip() or AI_URL).rstrip("/")


def _kept() -> dict[str, Any]:
    with _LOCK:
        if not _READ[0]:
            from sprigcast.output import keys

            try:
                found = json.loads(keys.get_key(ENTRY) or "{}")
            except Exception:  # the store can't be read here, or an entry that isn't ours
                log.debug("slothbloom ai: sign-in not read", exc_info=True)
                found = {}
            _KEPT.clear()
            _KEPT.update(found if isinstance(found, dict) else {})
            _READ[0] = True
        return _KEPT


def _keep(**new: Any) -> None:
    from sprigcast.output import keys

    with _LOCK:
        _kept().update(new)
        keys.set_key(ENTRY, json.dumps(_KEPT))


def signed_in() -> bool:
    return bool(_kept().get("refresh"))


def sign_out() -> None:
    """Forget the sign-in on this computer."""
    from sprigcast.output import keys

    with _LOCK:
        _KEPT.clear()
        _READ[0] = True
        MONTH.clear()
        _REST.clear()
        keys.set_key(ENTRY, "")
    log.info("slothbloom ai: signed out")


# Sign in with Discord -----------------------------------------------------------------------------------------

class Flow:
    """One sign-in, as SignInDialog runs it: begin() on the UI thread, finish() on its worker."""

    def __init__(self, url: str, waiter, verifier: str):
        self.url, self.waiter, self.verifier = url, waiter, verifier

    def finish(self, cancelled: threading.Event | None = None):
        from sprigcast.output import service_signin

        code = self.waiter.wait(service_signin.WAIT_SECONDS, cancelled, "Discord")
        reply = service_signin._swap("discord", code, self.verifier, self.waiter.url, "Discord", keep=True)
        with _LOCK:
            _REST.clear()
            _keep(**_tokens(reply), **{"pass": "", "until": 0, "features": []})
        log.info("slothbloom ai: signed in")
        return service_signin.Fetched(account="Discord", key="")


def begin(_service: str = "discord") -> Flow:
    from sprigcast.output.oauth_loopback import SignInError, Waiter, pkce_pair

    verifier, challenge = pkce_pair()
    waiter = Waiter(PORT, label="Discord", key=False)
    params = {"response_type": "code", "client_id": CLIENT_ID, "redirect_uri": waiter.url, "scope": SCOPES,
              "code_challenge": challenge, "code_challenge_method": "S256", "state": waiter.state}
    try:
        waiter.start()
    except OSError as exc:
        raise SignInError(f"Port {PORT} is busy, so Discord sign-in can't finish. Close what uses it and try "
                          "again.") from exc
    return Flow(f"{AUTH}?{urllib.parse.urlencode(params)}", waiter, verifier)


def _tokens(reply: dict) -> dict[str, Any]:
    return {"refresh": str(reply.get("refresh_token") or _kept().get("refresh") or ""),
            "access": str(reply.get("access_token") or ""),
            "access_until": time.time() + float(reply.get("expires_in") or 3600) - 60}


def _access() -> str:
    """A Discord token that still works, renewed when it ran out."""
    from sprigcast.output import service_signin
    from sprigcast.output.oauth_loopback import HELPER_TIMEOUT, SignInError, post_form

    kept = _kept()
    if not kept.get("refresh"):
        raise AIError("Sign in with Discord first (Tools > Chat > AI, SlothBloom AI).")
    if kept.get("access") and time.time() < float(kept.get("access_until") or 0):
        return kept["access"]
    try:
        reply = post_form(service_signin.helper_url(), {"service": "discord", "grant_type": "refresh_token",
                                                        "refresh_token": kept["refresh"]},
                          "SprigCast's sign-in helper", timeout=HELPER_TIMEOUT)
    except SignInError as exc:
        raise AIError("SprigCast's sign-in helper couldn't be reached. Is the internet on?") from exc
    if not reply.get("access_token"):
        if reply.get("error") == "invalid_grant" or reply.get("status") == 401:  # Discord no longer takes it: only a new sign-in helps
            sign_out()
            raise AIError("Your Discord sign-in ran out. Sign in again (Tools > Chat > AI, SlothBloom AI).")
        raise AIError("Discord didn't answer. Try again in a moment.")
    _keep(**_tokens(reply))
    return _KEPT["access"]


def _membership() -> dict[str, Any]:
    """Ask the sign-in helper what this Discord account has: {"member", "features", "pass"...}."""
    from sprigcast.output import service_signin
    from sprigcast.output.oauth_loopback import HELPER_TIMEOUT, SignInError, post_form

    url = service_signin.helper_url().rsplit("/", 1)[0] + "/membership"
    for attempt in (1, 2):
        try:
            reply = post_form(url, {"access_token": _access()}, "SprigCast's sign-in helper", timeout=HELPER_TIMEOUT)
        except SignInError as exc:
            raise AIError("SprigCast's sign-in helper couldn't be reached. Is the internet on?") from exc
        if reply.get("status") == 401 and attempt == 1:
            _keep(access="", access_until=0)
            continue
        break
    if "error" in reply:
        raise AIError("Your membership couldn't be checked right now. Try again in a moment.")
    features = [str(f) for f in reply.get("features") or []]
    _keep(**{"pass": str(reply.get("pass") or ""), "features": features,
             "until": time.time() + float(reply.get("expires_in") or 0)})
    log.info("slothbloom ai: membership checked (%s)", "active" if "ai" in features else "not active")
    return reply


def _pass(fresh: bool = False) -> str:
    with _LOCK:
        kept = _kept()
        if fresh or not kept.get("pass") or time.time() > float(kept.get("until") or 0) - PASS_SPARE_S:
            _membership()
        if "ai" not in (_KEPT.get("features") or []) or not _KEPT.get("pass"):
            why = "This Discord account isn't a SlothBloom AI member yet."
            _REST["all"] = (time.time() + 900, why)
            raise AIError(why)
        return _KEPT["pass"]


# Asking -------------------------------------------------------------------------------------------------------

_OUT = urllib.request.build_opener()


def _call(path: str, body: dict | None, timeout: float) -> tuple[int, dict]:
    """(status, answer) with the pass; a pass turned down is renewed once."""
    from sprigcast.output.oauth_loopback import HEADERS

    status, found = 0, {}
    for fresh in (False, True):
        headers = {**HEADERS, "Authorization": f"Bearer {_pass(fresh)}", "Content-Type": "application/json"}
        request = urllib.request.Request(_ai_url() + path, headers=headers, method="POST" if body else "GET",
                                         data=json.dumps(body).encode() if body else None)
        try:
            with _OUT.open(request, timeout=timeout) as reply:
                status, raw = 200, reply.read()
        except urllib.error.HTTPError as exc:
            status, raw = exc.code, exc.read()
        except (urllib.error.URLError, ConnectionError, OSError) as exc:
            if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
                raise AIError(f"{NAME} took too long to answer.") from exc
            raise AIError(f"{NAME} couldn't be reached. Is the internet on?") from exc
        try:
            found = json.loads(raw or b"{}")
        except ValueError:
            found = {}
        found = found if isinstance(found, dict) else {}
        if status != 401:
            break
    return status, found


def day(at: float) -> str:
    """"January 1", for when the month starts over (the service counts in UTC)."""
    when = time.gmtime(at)
    return f"{time.strftime('%B', when)} {when.tm_mday}"


WHAT = {"reply": "replies", "summary": "summaries", "notes": "memory notes"}


def _refused(status: int, found: dict, kind: str) -> AIError:
    error, renews = found.get("error"), float(found.get("renews") or 0)
    if error == "used_up":
        why = f"This month's {WHAT[kind]} are used up. They start over on {day(renews)}." if renews else (
            f"This month's {WHAT[kind]} are used up.")
        _REST[kind] = (renews or time.time() + 3600, why)
    elif error == "paused":
        why = f"{NAME} is paused for everyone right now. The free AI and My Own Account still work."
        _REST["all"] = (time.time() + 900, why)
    elif error == "not_a_member":
        why = "Your SlothBloom AI membership isn't active."
        _keep(**{"pass": "", "until": 0})
    elif error == "slow_down":
        why = "Too many questions in a minute. The bot waits a little."
        _REST["all"] = (time.time() + 60, why)
    elif error == "not_set_up":
        why = f"{NAME} isn't open yet."
        _REST["all"] = (time.time() + 900, why)
    elif error == "bad_request":
        why = "That was too long for the AI. Try a shorter Persona."
    else:
        why = f"{NAME} is busy. Try again in a moment."
    log.info("slothbloom ai: no answer (%s, %s)", status, error or "no detail")
    return AIError(why)


def ask(kind: str, system: str, text: str, max_words: int, timeout: float) -> str:
    """One answer ("" when the AI chose not to answer). kind: reply, summary or notes. Raises AIError."""
    for which in ("all", kind):
        until, why = _REST.get(which, (0.0, ""))
        if time.time() < until:
            raise AIError(why)
    if len(system) > SYSTEM_MAX:  # the persona and the question itself matter most: the middle (memory notes) gives way
        system = f"{system[:1200]} {system[1201 - SYSTEM_MAX:]}"
    body = {"kind": kind, "system": system, "text": text[-8000:], "max_words": max_words}
    status, found = _call("/v1/ask", body, max(timeout, 25.0) if kind == "reply" else max(timeout, 60.0))
    if status != 200:
        raise _refused(status, found, kind)
    MONTH.update({k: found[k] for k in ("left", "renews") if k in found})
    return str(found.get("text") or "")


def usage() -> dict[str, Any]:
    status, found = _call("/v1/usage", None, 15.0)
    if status != 200:
        raise _refused(status, found, "reply")
    MONTH.update({k: found[k] for k in ("left", "limits", "renews") if k in found})
    return found


def status(fresh: bool = False) -> dict[str, Any]:
    """For the window: {"signed_in", "member", "usage", "why"}. fresh asks Discord again (Check Again)."""
    out: dict[str, Any] = {"signed_in": signed_in(), "member": False, "usage": None, "why": ""}
    if not out["signed_in"]:
        return out
    try:
        if fresh:
            _REST.clear()
            _pass(True)
        else:
            _pass()
        out["member"] = True
        out["usage"] = usage()
    except AIError as exc:
        out["why"] = str(exc)
        out["signed_in"] = signed_in()  # (a sign-in that ran out is gone now)
    return out


def room_to_join() -> bool:
    """Replies to spare for joining in by itself: the last fifth of the month is kept for viewers who ask."""
    if _REST.get("reply", (0.0, ""))[0] > time.time() or _REST.get("all", (0.0, ""))[0] > time.time():
        return False
    left = (MONTH.get("left") or {}).get("replies")
    most = (MONTH.get("limits") or {}).get("replies") or 5000
    return left is None or left > most * KEEP_BACK
