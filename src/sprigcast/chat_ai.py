"""Free AI replies for the Chat Bot (user 2026-12-19: "make the AI replies for free ... add it as a feature which
explains how to setup the free ai replies"). Off until you turn it on.

Free only: the model runs on your own computer (or one on your home network) in a free runner such as Ollama,
llama.cpp's server or LM Studio, which all answer the same OpenAI-style /v1/chat/completions. No paid service, no
keys: an address that isn't this computer or your home network is refused.

Only lines that talk to the bot (its name, or one of the names you give it) get a reply, one at a time, each viewer
once per cooldown, on a helper thread with a hard timeout, so a slow model never holds the window or stacks up.
The model's words are cut to one short line with no links, and never start with "!" or "/" (no commands). Nothing
here writes chat words or names to the log. Setup guide: docs/help/chat-bot-ai.md.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

log = logging.getLogger(__name__)

DEFAULT_URL = "http://127.0.0.1:11434"  # Ollama's own address
DEFAULT_MODEL = "llama3.2:1b"
PERSONA = ("You are {bot}, the friendly chat bot on {channel}'s live stream. Answer in one short, kind sentence. "
           "If you don't know, say so. Never give links, never pretend to be the streamer.")
TIMEOUT_S = (3, 30)  # the shortest and longest wait you can set
MAX_WORDS = (5, 60)
COOLDOWN_S = 30  # each viewer, at most one AI reply this often
GAP_S = 5.0  # and the bot as a whole, at most one this often
_LINK = re.compile(r"(?:https?://)?(?:www\.)?(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?", re.IGNORECASE)


class AIError(Exception):
    """Worded for the person."""


def defaults() -> dict[str, Any]:
    return {"enabled": False, "url": DEFAULT_URL, "model": DEFAULT_MODEL, "persona": PERSONA, "names": [],
            "who": "everyone", "places": ["twitch", "youtube", "kick"], "cooldown_s": COOLDOWN_S, "timeout_s": 12,
            "max_words": 30}


def _int(value, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def clean(raw: Any, places: tuple[str, ...], who: tuple[str, ...]) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    out = defaults()
    out["enabled"] = bool(raw.get("enabled", False))
    url = str(raw.get("url") or DEFAULT_URL).strip().rstrip("/")[:200]
    out["url"] = url if local(url) else DEFAULT_URL
    out["model"] = str(raw.get("model") or DEFAULT_MODEL).strip()[:80] or DEFAULT_MODEL
    out["persona"] = str(raw.get("persona") or PERSONA).strip()[:600] or PERSONA
    names = [str(n).strip().lstrip("@").lower()[:40] for n in raw.get("names") or [] if str(n).strip()]
    out["names"] = list(dict.fromkeys(n for n in names if n))[:5]
    out["who"] = raw.get("who") if raw.get("who") in who else "everyone"
    picked = [p for p in raw.get("places") or out["places"] if p in places]
    out["places"] = picked or list(out["places"])
    out["cooldown_s"] = _int(raw.get("cooldown_s"), COOLDOWN_S, 5, 3600)
    out["timeout_s"] = _int(raw.get("timeout_s"), 12, *TIMEOUT_S)
    out["max_words"] = _int(raw.get("max_words"), 30, *MAX_WORDS)
    return out


def local(url: str) -> bool:
    """This computer or your home network only (free runners), never a paid service on the internet."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        return False
    if host == "localhost" or host.endswith((".local", ".lan")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def addressed(text: str, names: set[str]) -> bool:
    """The line talks to the bot: @name anywhere, or the name as its first word ("sprout, what game is this")."""
    low = str(text or "").lower()
    words = re.findall(r"@?[\w]+", low)
    return any(f"@{n}" in words for n in names) or bool(words and words[0].lstrip("@") in names)


def tidy(words: str, most: int, limit: int) -> str:
    """The model's answer as one safe chat line: no links, no command at the start, at most `most` words."""
    line = " ".join(_LINK.sub("", str(words or "")).split())
    line = line.lstrip("!/ ").strip().strip('"').strip()
    cut = line.split()
    if len(cut) > most:
        line = " ".join(cut[:most]).rstrip(",;:") + "…"
    return line[:limit]


# Asking the model -------------------------------------------------------------------------------------------

_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # a local runner: never through a proxy


def _post(url: str, body: dict, timeout: float) -> dict:
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    with _DIRECT.open(request, timeout=timeout) as reply:  # local only: local() checked
        return json.loads(reply.read().decode("utf-8", "replace") or "{}")


def _get(url: str, timeout: float) -> dict:
    with _DIRECT.open(url, timeout=timeout) as reply:  # local only
        return json.loads(reply.read().decode("utf-8", "replace") or "{}")


def ask(setting: dict, system: str, user_line: str) -> str:
    """One answer from the model (a helper thread only). Raises AIError worded for you."""
    url = setting["url"]
    if not local(url):
        raise AIError("AI replies only talk to a model on this computer or your home network.")
    body = {"model": setting["model"], "stream": False, "temperature": 0.7,
            "max_tokens": max(16, setting["max_words"] * 2),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_line[:400]}]}
    try:
        found = _post(f"{url}/v1/chat/completions", body, float(setting["timeout_s"]))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise AIError(f"The runner doesn't have the model {setting['model']}. Pull it first "
                          f"(Ollama: ollama pull {setting['model']}).") from exc
        raise AIError(f"The AI runner said no ({exc.code}).") from exc
    except (urllib.error.URLError, ConnectionError, OSError) as exc:
        if isinstance(getattr(exc, "reason", exc), TimeoutError) or isinstance(exc, TimeoutError):
            raise AIError(f"The model took longer than {setting['timeout_s']} s.") from exc
        raise AIError("No AI runner answered there. Is Ollama (or your runner) open?") from exc
    except ValueError as exc:
        raise AIError("The AI runner's answer couldn't be read.") from exc
    choices = found.get("choices") or [{}]
    return str(((choices[0] or {}).get("message") or {}).get("content") or "")


def models(url: str, timeout: float = 4.0) -> list[str]:
    """The models the runner has (OpenAI-style /v1/models). Raises AIError. A helper thread only."""
    if not local(url):
        raise AIError("Use an address on this computer or your home network.")
    try:
        found = _get(f"{url.rstrip('/')}/v1/models", timeout)
    except (urllib.error.URLError, ConnectionError, OSError, ValueError) as exc:
        raise AIError("No AI runner answered there. Is Ollama (or your runner) open?") from exc
    return [str(m.get("id")) for m in found.get("data") or [] if isinstance(m, dict) and m.get("id")]


def test(setting: dict, bot: str = "the bot", channel: str = "this") -> dict[str, Any]:
    """The setup guide's Test button: {"ok", "reply", "why", "ms"}. A helper thread only."""
    started = time.monotonic()
    try:
        words = ask(setting, persona_for(setting, bot, channel), "Say hi to chat in a few words.")
        reply = tidy(words, setting["max_words"], 200)
        return {"ok": bool(reply), "reply": reply, "why": "" if reply else "The model answered with nothing.",
                "ms": int((time.monotonic() - started) * 1000)}
    except AIError as exc:
        return {"ok": False, "reply": "", "why": str(exc), "ms": int((time.monotonic() - started) * 1000)}


def persona_for(setting: dict, bot: str, channel: str) -> str:
    return setting["persona"].replace("{bot}", bot or "the bot").replace("{channel}", channel or "this")


# One at a time ----------------------------------------------------------------------------------------------

class _Gate:
    def __init__(self):
        self.lock = threading.Lock()
        self.busy = False
        self.last = -1e9
        self.viewer: dict[str, float] = {}

    def take(self, viewer: str, now: float, cooldown: float) -> bool:
        with self.lock:
            if self.busy or now - self.last < GAP_S or now - self.viewer.get(viewer, -1e9) < cooldown:
                return False
            self.busy, self.last = True, now
            self.viewer[viewer] = now
            if len(self.viewer) > 2000:
                self.viewer.pop(next(iter(self.viewer)))
            return True

    def done(self) -> None:
        with self.lock:
            self.busy = False


GATE = _Gate()
