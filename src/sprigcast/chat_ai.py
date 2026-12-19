"""Free AI replies for the Chat Bot (user 2026-12-19: "make the AI replies for free ... add it as a feature which
explains how to setup the free ai replies"). Off until you turn it on.

Free only: the model runs on your own computer (or one on your home network) in a free runner such as Ollama,
llama.cpp's server or LM Studio, which all answer the same OpenAI-style /v1/chat/completions. No paid service, no
keys: an address that isn't this computer or your home network is refused.

Only lines that talk to the bot (its name, or one of the names you give it) get a reply, one at a time, each viewer
once per cooldown, on a helper thread with a hard timeout, so a slow model never holds the window or stacks up.
The model's words are cut to one short line with no links, and never start with "!" or "/" (no commands). Nothing
here writes chat words or names to the log. Setup guide: docs/help/ai.md.

Its own section, Tools > AI (user 2026-12-19, a 0.7 feature): settings in chat-ai.json, not the Chat Bot's file.
Only on a computer that can run a model (can_run()); anywhere else the section is greyed with why. Also:
- Chat Summary: what chat said in the last minutes, for you (summarize), and an optional !recap for viewers.
- Chat Memory: short notes the model learns from your chat (running jokes, what regulars like, facts about the
  channel), kept only on this computer in chat-ai-memory.json; you can read, change or forget each one.
Chat lines are held in memory only (the last RECENT_MAX lines), never written to a file or the log.
"""

from __future__ import annotations

import collections
import ipaddress
import json
import logging
import re
import sys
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


FILE = "chat-ai.json"
MEMORY_FILE = "chat-ai-memory.jsonl"
PLACES = ("twitch", "youtube", "kick", "tiktok")
WHO = ("everyone", "subscribers", "vips", "moderators")
RECAP_COOLDOWN_S = 300


def defaults() -> dict[str, Any]:
    return {"enabled": False, "url": DEFAULT_URL, "model": DEFAULT_MODEL, "persona": PERSONA, "names": [],
            "who": "everyone", "places": ["twitch", "youtube", "kick"], "cooldown_s": COOLDOWN_S, "timeout_s": 12,
            "max_words": 30, "learn": True,
            "recap": {"enabled": False, "who": "everyone", "cooldown_s": RECAP_COOLDOWN_S}}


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
    out["learn"] = bool(raw.get("learn", True))
    recap = raw.get("recap") if isinstance(raw.get("recap"), dict) else {}
    out["recap"] = {"enabled": bool(recap.get("enabled", False)),
                    "who": recap.get("who") if recap.get("who") in who else "everyone",
                    "cooldown_s": _int(recap.get("cooldown_s"), RECAP_COOLDOWN_S, 30, 3600)}
    return out


# Its own settings (Tools > AI) ------------------------------------------------------------------------------

_LOCK = threading.Lock()
_DATA: dict[str, Any] = {}


def _path():
    from sprigcast import community

    return community.data_file(FILE)


def load() -> dict[str, Any]:
    """The AI settings (a copy)."""
    with _LOCK:
        if not _DATA:
            from sprigcast import community

            _DATA.update(clean(community.load_json(_path()), PLACES, WHO))
        return json.loads(json.dumps(_DATA))


def save(setting: dict) -> dict[str, Any]:
    """Check and keep the settings. Raises ValueError worded for the window: turning AI replies on is refused on a
    computer that can't run a model (can_run())."""
    checked = clean(setting, PLACES, WHO)
    if checked["enabled"] and SPEC.get("ok") is False:
        raise ValueError(SPEC["why"])
    with _LOCK:
        _DATA.clear()
        _DATA.update(checked)
        from sprigcast import community

        community.save_json(_path(), _DATA)
    log.info("chat ai: saved (on: %s)", checked["enabled"])
    try:
        from sprigcast import chat_bot

        chat_bot._chat_wanted_changed()  # chat is read for the AI too
    except Exception:
        log.debug("chat ai: chat want refresh failed", exc_info=True)
    return load()


def on() -> bool:
    """AI replies are turned on and this computer can run them."""
    return bool(load()["enabled"]) and allowed()


# Can this computer run a model? -----------------------------------------------------------------------------

MIN_MEMORY_GB = 8
CPU_MEMORY_GB = 16  # with no graphics card the model and SprigCast share the processor and memory
CPU_THREADS = 8
SPEC: dict[str, Any] = {}  # the last can_run() answer


def judge(memory_gb: float, threads: int, cpu: str, gpus: tuple[str, ...] | list[str], apple_chip: bool,
          intel_mac: bool = False) -> dict[str, Any]:
    """Whether a small model can answer chat here while you stream: {"ok", "why", "how", "notes"}. how: "graphics"
    (a graphics card or an Apple chip runs it), "processor" (a newer processor with room to spare), "" (can't).
    why: the plain reason it can't, worded for this system."""
    from sprigcast.app import lowend

    have = f"{memory_gb:.0f} GB of memory, {threads} processor threads"
    card = "" if intel_mac else next((g for g in gpus if lowend.CARD_GPU.search(g)), "")
    out: dict[str, Any] = {"ok": False, "why": "", "how": "", "notes": [], "memory_gb": round(memory_gb, 1),
                           "threads": threads, "graphics": card or ("Apple chip" if apple_chip else "")}
    if memory_gb < MIN_MEMORY_GB - 0.5:  # "8 GB" PCs report a little under 8
        out["why"] = (f"AI replies need at least {MIN_MEMORY_GB} GB of memory to run a model next to SprigCast. "
                      f"This PC has {memory_gb:.0f} GB.")
    elif apple_chip or card:
        out.update(ok=True, how="graphics")
        if memory_gb < CPU_MEMORY_GB - 0.5:
            out["notes"].append("Keep to a small model (1B to 3B): this PC has "
                                f"{memory_gb:.0f} GB of memory.")
    elif threads >= CPU_THREADS and memory_gb >= CPU_MEMORY_GB - 0.5 and not lowend.older_cpu(cpu):
        out.update(ok=True, how="processor")
        out["notes"].append("No graphics card the runner can use, so the processor runs the model: keep the "
                            "smallest model (llama3.2:1b) and expect a few seconds a reply.")
    else:
        out["why"] = ("AI replies need a graphics card (or an Apple chip), or a newer processor with "
                      f"{CPU_THREADS} or more threads and {CPU_MEMORY_GB} GB of memory. This PC has {have}"
                      + (" and no graphics card the runner can use." if not card else "."))
    from sprigcast.core.lang import machine_words

    out["why"] = machine_words(out["why"])
    out["notes"] = [machine_words(n) for n in out["notes"]]
    return out


def can_run(fresh: bool = False) -> dict[str, Any]:
    """judge() for this computer, looked at once (a helper thread the first time: it reads the graphics names)."""
    if SPEC and not fresh:
        return dict(SPEC)
    import platform

    try:
        import psutil

        memory_gb = psutil.virtual_memory().total / 2**30
    except Exception:  # noqa: BLE001
        memory_gb = 0.0
    from sprigcast.app import lowend
    from sprigcast.core import systems

    try:
        gpus, cpu = lowend.gpu_names_shown(), lowend.cpu_name()
    except Exception:  # noqa: BLE001
        gpus, cpu = (), ""
    mac = sys.platform == "darwin"
    arm = mac and platform.machine() == "arm64"
    found = judge(memory_gb, systems.usable_threads(), cpu, gpus, arm, intel_mac=mac and not arm)
    SPEC.clear()
    SPEC.update(found)
    log.info("chat ai: this computer %s run a model (%s)", "can" if found["ok"] else "can't",
             found["how"] or "short")
    return dict(found)


def allowed() -> bool:
    """False only once can_run() said this computer can't (unknown counts as yes until it's looked at)."""
    return SPEC.get("ok") is not False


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


def ask(setting: dict, system: str, user_line: str, most: int = 400) -> str:
    """One answer from the model (a helper thread only). Raises AIError worded for you."""
    url = setting["url"]
    if not local(url):
        raise AIError("AI replies only talk to a model on this computer or your home network.")
    body = {"model": setting["model"], "stream": False, "temperature": 0.7,
            "max_tokens": max(16, setting["max_words"] * 2),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_line[-most:]}]}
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

    def wait_take(self, wait_s: float) -> bool:
        """For a summary or learning: the next free turn within wait_s (no cooldowns), else False."""
        end = time.monotonic() + wait_s
        while True:
            with self.lock:
                if not self.busy:
                    self.busy = True
                    return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.25)



GATE = _Gate()


GATE_WAIT_S = 20.0


# What chat said (in memory only) ----------------------------------------------------------------------------

RECENT_MAX = 600
RECENT: collections.deque = collections.deque(maxlen=RECENT_MAX)  # (time.time(), platform, user, text)
_UNLEARNED = [0]  # lines heard since the model last learned from chat


def hear(message, at: float | None = None) -> None:
    """A chat line (the Chat Bot's once-a-second look, only while AI replies are on). Never written anywhere."""
    if getattr(message, "notice", False) or getattr(message, "ignored", ""):
        return
    text = " ".join(_LINK.sub("", str(getattr(message, "text", "") or "")).split())[:300]
    if text:
        RECENT.append((at if at is not None else time.time(), message.platform, str(message.user)[:40], text))
        _UNLEARNED[0] += 1


def transcript(minutes: float | None = None, most_chars: int = 6000, now: float | None = None) -> list[str]:
    """The newest lines as "name: words", oldest first, within most_chars (and the last `minutes`, if given)."""
    now = time.time() if now is None else now
    lines, size = [], 0
    for at, _platform, user, text in reversed(RECENT):
        if minutes is not None and now - at > minutes * 60:
            break
        line = f"{user}: {text}"
        size += len(line) + 1
        if size > most_chars:
            break
        lines.append(line)
    return lines[::-1]


SUMMARY_ASK = ("Here is the chat from the last {minutes} minutes of {channel}'s live stream. Sum it up for the "
               "streamer in 3 to 5 short points, one per line starting with '- ': what chat talked about, questions "
               "still waiting for an answer, and the mood. Use only what the chat says. Plain words, no links.")
RECAP_ASK = ("Here is the recent chat of {channel}'s live stream. In one or two short, friendly sentences, tell a "
             "viewer who just joined what's going on. Use only what the chat says. No names, no links.")


def summarize(minutes: float = 30, bot: str = "the bot", channel: str = "this") -> dict[str, Any]:
    """Tools > AI's Chat Summary: {"ok", "summary", "why", "lines"}. A helper thread only."""
    lines = transcript(minutes)
    if len(lines) < 3:
        return {"ok": False, "summary": "", "why": "Chat hasn't said enough yet to sum up.", "lines": len(lines)}
    setting = load()
    ask_words = SUMMARY_ASK.format(minutes=int(minutes), channel=channel or "this")
    try:
        words = _long_ask(setting, ask_words, lines, 400)
    except AIError as exc:
        return {"ok": False, "summary": "", "why": str(exc), "lines": len(lines)}
    points = [_LINK.sub("", p).strip() for p in words.splitlines() if p.strip()]
    summary = "\n".join(points)[:2000]
    return {"ok": bool(summary), "summary": summary, "why": "" if summary else "The model answered with nothing.",
            "lines": len(lines)}


def recap_line(limit: int, channel: str = "this") -> str:
    """!recap's answer for chat, one safe line, "" if chat said too little or the model failed. A helper thread."""
    lines = transcript(20)
    if len(lines) < 5:
        return ""
    setting = load()
    try:
        words = _long_ask(setting, RECAP_ASK.format(channel=channel or "this"), lines, 80)
    except AIError as exc:
        log.info("chat ai: no recap (%s)", exc)
        return ""
    return tidy(words, 45, limit)


def _long_ask(setting: dict, system: str, lines: list[str], tokens: int) -> str:
    """Ask with a chat transcript, waiting its turn; summaries get longer than a reply (up to 90 s)."""
    if not GATE.wait_take(GATE_WAIT_S):
        raise AIError("The AI is busy answering chat. Try again in a moment.")
    try:
        roomy = {**setting, "timeout_s": max(int(setting.get("timeout_s", 12)), 90), "max_words": tokens // 2}
        return ask(roomy, system, "\n".join(lines), most=8000)
    finally:
        GATE.done()


# Chat Memory ------------------------------------------------------------------------------------------------
# Locked (user 2026-12-19): only the model writes notes; you can only back the memory up or clear it. One note per
# line (JSON Lines, chat-ai-memory.jsonl): learning appends a line, never rewrites the file, and the file is trimmed
# by size (oldest notes go) only when it passes MEMORY_MAX_BYTES.

MEMORY_MAX_BYTES = 5 * 2**20  # about 30,000 notes
TRIM_TO = 0.8  # past the cap, the oldest go until it's this share of it
NOTE_LEN = 160
LEARN_EVERY = 150  # learn after this many new chat lines
CHANNEL_NOTES = 8  # how many notes about the channel each reply sees
VIEWER_NOTES = 3
_MEM_LOCK = threading.Lock()
_MEM: list[dict[str, Any]] = []  # oldest first, as in the file
_MEM_READ = [False]
# Never kept: e-mail addresses, phone-like numbers, street addresses, words about health or age.
_PRIVATE = re.compile(r"\S+@\S+\.\w+|\d[\d\s().-]{6,}\d|\b(?:street|st\.|avenue|ave\.|lives at|address|"
                      r"years old|\d+\s*yo\b|diagnos|illness|pregnan|medication)\b", re.IGNORECASE)


def _memory_path():
    from sprigcast import community

    return community.data_file(MEMORY_FILE)


def _line(note: dict[str, Any]) -> str:
    return json.dumps(note, ensure_ascii=False, separators=(",", ":")) + "\n"


def _mem() -> list[dict[str, Any]]:
    if not _MEM_READ[0]:
        path, notes = _memory_path(), []
        try:
            with open(path, encoding="utf-8") as file:  # (path None: no file, in tests)
                for row in file:
                    try:
                        note = _note(json.loads(row))
                    except ValueError:
                        continue  # a line cut short by a crash: the rest still count
                    if note:
                        notes.append(note)
        except (OSError, TypeError):
            pass
        _MEM[:] = notes
        _MEM_READ[0] = True
    return _MEM


def _note(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    text = " ".join(_LINK.sub("", str(raw.get("text") or "")).split())[:NOTE_LEN]
    if not text:
        return None
    return {"id": str(raw.get("id") or f"n{int(time.time() * 1000)}{len(text)}")[:40], "text": text,
            "about": str(raw.get("about") or "")[:80].lower(), "at": float(raw.get("at") or time.time())}


def _append(note: dict[str, Any]) -> None:
    path = _memory_path()
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as file:
            file.write(_line(note))
        if path.stat().st_size > MEMORY_MAX_BYTES:
            _trim(path)
    except OSError as exc:
        log.info("chat ai: memory not kept (%s)", type(exc).__name__)


def _trim(path) -> None:
    """Past the cap: the oldest notes go, written once through a temporary file."""
    size, keep = 0, []
    for note in reversed(_MEM):
        size += len(_line(note).encode())
        if size > MEMORY_MAX_BYTES * TRIM_TO:
            break
        keep.append(note)
    _MEM[:] = keep[::-1]
    spare = path.with_suffix(".tmp")
    with open(spare, "w", encoding="utf-8") as file:
        file.writelines(_line(n) for n in _MEM)
    spare.replace(path)
    log.info("chat ai: memory trimmed to %d notes", len(_MEM))


def memory() -> list[dict[str, Any]]:
    """Every note, newest first: {"id", "text", "about" ("" = the channel, else "twitch:name"), "at"}."""
    with _MEM_LOCK:
        return [dict(n) for n in reversed(_mem())]


def memory_stats() -> dict[str, Any]:
    """Tools > AI's Memory line: {"count", "bytes", "path"}."""
    with _MEM_LOCK:
        count = len(_mem())
    path = _memory_path()
    try:
        size = path.stat().st_size if path is not None else 0
    except OSError:
        size = 0
    return {"count": count, "bytes": size, "path": str(path or "")}


def backup(to_path) -> int:
    """Back Up…: a plain .jsonl copy of the memory at to_path. Bytes written (0 with no notes). Raises OSError."""
    from pathlib import Path

    with _MEM_LOCK:
        text = "".join(_line(n) for n in _mem())
    target = Path(to_path)
    target.write_text(text, encoding="utf-8")
    log.info("chat ai: memory backed up (%d notes)", text.count("\n"))
    return len(text.encode())


def remember(text: str, about: str = "") -> dict[str, Any] | None:
    """Keep a note the model learned. None when it's empty, private-looking or already known."""
    note = _note({"text": text, "about": about})
    if note is None or _PRIVATE.search(note["text"]):
        return None
    with _MEM_LOCK:
        notes = _mem()
        if any(_same(note["text"], n["text"]) for n in notes):
            return None
        notes.append(note)
        _append(note)
    return dict(note)


def clear() -> int:
    """Clear Memory: every note goes, and the file with them. How many went."""
    with _MEM_LOCK:
        count = len(_mem())
        _MEM.clear()
        path = _memory_path()
        try:
            if path is not None:
                path.unlink(missing_ok=True)
        except OSError as exc:
            log.info("chat ai: memory file not removed (%s)", type(exc).__name__)
    log.info("chat ai: memory cleared (%d notes)", count)
    return count


forget = clear  # (the earlier name)


def _same(a: str, b: str) -> bool:
    wa, wb = set(re.findall(r"\w+", a.lower())), set(re.findall(r"\w+", b.lower()))
    return bool(wa and wb) and len(wa & wb) / max(1, min(len(wa), len(wb))) >= 0.8


def notes_for(viewer: str = "") -> str:
    """What the model remembers, for a reply's instructions: the channel's newest notes, then this viewer's."""
    with _MEM_LOCK:
        notes = list(reversed(_mem()))
    channel = [n["text"] for n in notes if not n["about"]][:CHANNEL_NOTES]
    theirs = [n["text"] for n in notes if viewer and n["about"] == viewer.lower()][:VIEWER_NOTES]
    out = ""
    if channel:
        out += " What you remember about this stream: " + " ".join(f"- {t}" for t in channel)
    if theirs:
        out += " What you remember about the viewer talking to you: " + " ".join(f"- {t}" for t in theirs)
    return out


LEARN_ASK = ("Here is recent chat from {channel}'s live stream. Write up to 5 short lasting facts worth remembering "
             "for future streams: running jokes, what the stream is about, what regular viewers like or do. One per "
             "line starting with '- '. When a fact is about one viewer, start it with their name and a colon. Never "
             "write private details (real names, where someone lives, age, health, phone numbers, e-mails) and "
             "nothing unkind. If nothing is worth keeping, write NONE.")


def learn_wanted() -> bool:
    """Enough new chat to learn from, AI on with learning, and the model free right now (the Chat Bot's tick)."""
    if _UNLEARNED[0] < LEARN_EVERY or GATE.busy:
        return False
    setting = load()
    return bool(setting["enabled"] and setting["learn"]) and allowed()


def learn(channel: str = "this") -> list[dict[str, Any]]:
    """Ask the model what's worth remembering from the newest chat, and keep it. A helper thread only."""
    count, _UNLEARNED[0] = _UNLEARNED[0], 0
    lines = transcript()[-max(count, 20):]
    if len(lines) < 20:
        return []
    users = {}
    for _at, platform, user, _text in RECENT:
        users[user.lower()] = f"{platform}:{user.lower()}"
    try:
        words = _long_ask(load(), LEARN_ASK.format(channel=channel or "this"), lines, 200)
    except AIError as exc:
        log.info("chat ai: didn't learn (%s)", exc)
        return []
    kept = []
    for line in words.splitlines():
        line = line.strip()
        if not line.startswith(("-", "*", "•")) or "NONE" in line:
            continue
        line = line.lstrip("-*• ").strip()
        about = ""
        name, _colon, rest = line.partition(":")
        if rest and name.strip().lstrip("@").lower() in users:
            about, line = users[name.strip().lstrip("@").lower()], rest.strip()
        note = remember(line, about)
        if note:
            kept.append(note)
    log.info("chat ai: learned %d notes", len(kept))  # no words
    return kept
