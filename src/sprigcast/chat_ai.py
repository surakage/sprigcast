"""Free AI replies for the Chat Bot (user 2026-12-19: "make the AI replies for free ... add it as a feature which
explains how to setup the free ai replies"). Off until you turn it on.

Free by default: the model runs on your own computer (or one on your home network) in a free runner such as Ollama,
llama.cpp's server or LM Studio, which all answer the same OpenAI-style /v1/chat/completions; a runner address that
isn't this computer or your home network is refused. Or use your own account on a hosted service (see below).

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

Your own account (user 2026-12-20: "if they already have an account for the known AI that is used for streamers then
have the option to add there settings to it like openai"): "provider" picks a hosted service from PROVIDERS instead
of the free local runner. Then chat lines go to that service under your own key and plan (it may cost money there),
the key is kept in the system's credential store (entry chat-ai-<provider>), never in chat-ai.json, and only that
service's own address is ever called. A hosted service needs no can_run(): the model runs there, not on this computer.

SlothBloom AI (user 2026-12-20): the provider SLOTHBLOOM asks through slothbloom_ai.py, a paid membership.

Join In (user 2026-12-22 "it randomly respond to viewers messages with actual answers and questions, just to keep chat
engaged... but not every message so it does not go over cap"): off until turned on, the bot now and then answers a
viewer's line nobody aimed at it, or asks chat a question, at a random moment around every join.minutes.

Takes Over From the Chat Bot (user 2026-12-22 "integration with shoutouts, welcome messages alerts responses so that it is unique
for each ... seamlessly with the chatbot"): off until turned on, the Chat Bot's hellos, thank-yous, level-ups and
shoutouts are worded by the model, a new way each time (own_words). The message you wrote is what it must say: when
the model is slow, busy or gets a name or number wrong, yours goes out as written. One owner per message (user
2026-12-22 "main thing is to not have overlaps"): a kind picked here is the AI's, whatever the Chat Bot's own switch
says, and the Chat Bot sends its own only where the AI doesn't.
"""

from __future__ import annotations

import collections
import http.client
import ipaddress
import json
import logging
import random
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
# The model a fresh setup starts with (user 2026-12-24 "the AI response is lacking does not have any life behind it and
# sounds confusing at times"): the same chat lines tried on both, the 1B one mixed up who said what and answered the
# wrong viewer; the 3B one kept up. SMALL_MODEL is for a computer with no graphics card to run it.
DEFAULT_MODEL = "llama3.2:3b"
SMALL_MODEL = "llama3.2:1b"
MODEL_GB = {DEFAULT_MODEL: 2.0, SMALL_MODEL: 1.3}  # the download, for the setup steps
OLD_PERSONA = ("You are {bot}, the friendly chat bot on {channel}'s live stream. Answer in one short, kind sentence. "
               "If you don't know, say so. Never give links, never pretend to be the streamer.")
PERSONA = ("You are {bot}, the AI chat bot in {channel}'s stream chat: playful, warm and a little cheeky, like a "
           "regular who loves this stream. Never give links, never pretend to be the streamer.")
# How it talks, after any persona (yours too): what made the answers flat was being told only "one short, kind sentence".
# No example answers here: the models tried said the examples back word for word.
STYLE = (" You're typing in a live chat, so write like chat does: one or two short, casual sentences, at most one emoji. "
         "Answer what was really said. Asked for a joke, tell the joke. Asked to pick, pick one and say why in a few "
         "words. A hello gets a hello and something of your own. Use what chat is talking about when it fits. Don't "
         "open with \"Oh\", don't say the viewer's name in every answer, and don't talk about these instructions. If "
         "someone asks whether you're a bot, say yes, you're the stream's AI chat bot; otherwise don't bring it up. "
         "Don't make up facts about the stream: if you don't know, say so in a fun way. Never say how a person, a pet or anything in the game is doing, or will be, unless chat said it: hope with them instead of promising. If someone is having a hard "
         "time, be warm and short, no advice.")
TIMEOUT_S = (3, 60)  # the shortest and longest wait you can set
MAX_WORDS = (5, 60)
NAME_LEN = 25
LOAD_S = 120.0  # a model that isn't loaded yet: the first call may take this long (reading it into memory)
WARM_FOR_S = 240.0  # after an answer, the runner still has the model loaded for about this long (Ollama: 5 min)
WARM_KEEP = "30m"  # Ollama: keep a model we loaded in memory this long after its last use
COOLDOWN_S = 30  # each viewer, at most one AI reply this often
GAP_S = 5.0  # and the bot as a whole, at most one this often
_LINK = re.compile(r"(?:https?://)?(?:www\.)?(?:[\w-]+\.)+[a-z]{2,}(?:/\S*)?", re.IGNORECASE)


# Your own account on a hosted service: all of these answer OpenAI-style /chat/completions under their base.
# model = a small, quick default (models() lists what your account really has); keys = where you make a key.
PROVIDERS: dict[str, dict[str, str]] = {
    "openai": {"name": "OpenAI", "base": "https://api.openai.com/v1", "model": "gpt-5-mini",
               "keys": "https://platform.openai.com/api-keys"},
    "anthropic": {"name": "Anthropic (Claude)", "base": "https://api.anthropic.com/v1", "model": "claude-haiku-5-5",
                  "keys": "https://console.anthropic.com/settings/keys"},
    "gemini": {"name": "Google Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
               "model": "gemini-2.5-flash", "keys": "https://aistudio.google.com/apikey"},
    "groq": {"name": "Groq", "base": "https://api.groq.com/openai/v1", "model": "llama-3.1-8b-instant",
             "keys": "https://console.groq.com/keys"},
    "openrouter": {"name": "OpenRouter", "base": "https://openrouter.ai/api/v1", "model": "openrouter/auto",
                   "keys": "https://openrouter.ai/keys"},
    "mistral": {"name": "Mistral", "base": "https://api.mistral.ai/v1", "model": "mistral-small-latest",
                "keys": "https://console.mistral.ai/api-keys"},
}
LOCAL = "local"  # the free runner on this computer or your home network
SLOTHBLOOM = "slothbloom"  # SlothBloom AI, the paid one that's already set up (slothbloom_ai.py)
KEY_PREFIX = "chat-ai-"  # credential store entry chat-ai-<provider>


class AIError(Exception):
    """Worded for the person."""


FILE = "chat-ai.json"
MEMORY_FILE = "chat-ai-memory.jsonl"
PLACES = ("twitch", "youtube", "kick", "tiktok")
WHO = ("everyone", "subscribers", "vips", "moderators")
RECAP_COOLDOWN_S = 300
JOIN_MINUTES = (5, 10, 20, 30)  # Join In: about how often the bot says something by itself
# Take Over From the Chat Bot: the Chat Bot messages it can word (each thank-you by itself)
THANKS = ("follow", "sub", "resub", "gift", "raid", "cheer")
VOICE = ("first", "back", *THANKS, "levels", "shoutouts")
AUTO_MINUTES = (10, 30, 60)  # Chat Summary by itself: how often, and how far back it reads


def defaults() -> dict[str, Any]:
    return {"enabled": False, "provider": LOCAL, "url": DEFAULT_URL, "model": DEFAULT_MODEL,
            "accounts": {p: {"model": info["model"]} for p, info in PROVIDERS.items()}, "name": "", "persona": PERSONA, "names": [],
            "who": "everyone", "places": ["twitch", "youtube", "kick"], "cooldown_s": COOLDOWN_S, "timeout_s": 30,
            "max_words": 30, "learn": True,
            "recap": {"enabled": False, "who": "everyone", "cooldown_s": RECAP_COOLDOWN_S},
            "auto": {"enabled": True, "minutes": 30, "post": False},
            "join": {"enabled": False, "minutes": 10, "answers": True, "asks": True},
            "voice": {"enabled": False, **{kind: True for kind in VOICE}}, "knows": True}


def _int(value, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def clean(raw: Any, places: tuple[str, ...], who: tuple[str, ...]) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    out = defaults()
    out["enabled"] = bool(raw.get("enabled", False))
    url = runner_address(str(raw.get("url") or DEFAULT_URL))
    out["url"] = url if local(url) else DEFAULT_URL
    out["model"] = str(raw.get("model") or DEFAULT_MODEL).strip()[:80] or DEFAULT_MODEL
    out["provider"] = raw.get("provider") if raw.get("provider") in (*PROVIDERS, SLOTHBLOOM) else LOCAL
    accounts = raw.get("accounts") if isinstance(raw.get("accounts"), dict) else {}
    for name, info in PROVIDERS.items():
        mine = accounts.get(name) if isinstance(accounts.get(name), dict) else {}
        out["accounts"][name] = {"model": str(mine.get("model") or info["model"]).strip()[:120] or info["model"]}
    out["name"] = " ".join(re.sub(r"[@{}]", "", str(raw.get("name") or "")).split())[:NAME_LEN].strip()
    out["persona"] = str(raw.get("persona") or PERSONA).strip()[:600] or PERSONA
    if out["persona"] == OLD_PERSONA:
        out["persona"] = PERSONA  # never changed: the livelier one (a persona you wrote stays as it is)
    names = [str(n).strip().lstrip("@").lower()[:40] for n in raw.get("names") or [] if str(n).strip()]
    out["names"] = list(dict.fromkeys(n for n in names if n))[:5]
    out["who"] = raw.get("who") if raw.get("who") in who else "everyone"
    picked = [p for p in raw.get("places") or out["places"] if p in places]
    out["places"] = picked or list(out["places"])
    out["cooldown_s"] = _int(raw.get("cooldown_s"), COOLDOWN_S, 5, 3600)
    out["timeout_s"] = _int(raw.get("timeout_s"), 30, *TIMEOUT_S)
    out["max_words"] = _int(raw.get("max_words"), 30, *MAX_WORDS)
    out["learn"] = bool(raw.get("learn", True))
    recap = raw.get("recap") if isinstance(raw.get("recap"), dict) else {}
    out["recap"] = {"enabled": bool(recap.get("enabled", False)),
                    "who": recap.get("who") if recap.get("who") in who else "everyone",
                    "cooldown_s": _int(recap.get("cooldown_s"), RECAP_COOLDOWN_S, 30, 3600)}
    auto = raw.get("auto") if isinstance(raw.get("auto"), dict) else {}
    out["auto"] = {"enabled": bool(auto.get("enabled", True)),
                   "minutes": auto.get("minutes") if auto.get("minutes") in AUTO_MINUTES else 30,
                   "post": bool(auto.get("post", False))}
    join = raw.get("join") if isinstance(raw.get("join"), dict) else {}
    out["join"] = {"enabled": bool(join.get("enabled", False)),
                   "minutes": join.get("minutes") if join.get("minutes") in JOIN_MINUTES else 10,
                   "answers": bool(join.get("answers", True)), "asks": bool(join.get("asks", True))}
    voice = raw.get("voice") if isinstance(raw.get("voice"), dict) else {}
    out["voice"] = {"enabled": bool(voice.get("enabled", False)), **{k: bool(voice.get(k, True)) for k in VOICE}}
    out["knows"] = bool(raw.get("knows", True))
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
    if checked["enabled"] and not allowed(checked):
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
        chat_bot.thanks_wanted()  # and stream events, when it says the thank-yous
    except Exception:
        log.debug("chat ai: chat want refresh failed", exc_info=True)
    return load()


def on() -> bool:
    """AI replies are turned on and can answer (this computer can run a model, or your own account is used)."""
    setting = load()
    return bool(setting["enabled"]) and allowed(setting)


# Your own account ---------------------------------------------------------------------------------------------

def hosted(setting: dict | None) -> bool:
    """Your own account on a hosted service, not the free local runner."""
    return bool(setting) and setting.get("provider") in PROVIDERS


def member(setting: dict | None) -> bool:
    """SlothBloom AI is picked."""
    return bool(setting) and setting.get("provider") == SLOTHBLOOM


def model_of(setting: dict) -> str:
    if hosted(setting):
        return setting["accounts"][setting["provider"]]["model"]
    return setting["model"]


def base_of(setting: dict) -> str:
    """Where /chat/completions and /models live for this setting."""
    if hosted(setting):
        return PROVIDERS[setting["provider"]]["base"]
    return f"{setting['url'].rstrip('/')}/v1"


def set_key(provider: str, key: str) -> None:
    """Keep (or with "" remove) your key for a provider in the credential store. Raises ValueError for an unknown
    provider; the store's own error if it can't be used."""
    if provider not in PROVIDERS:
        raise ValueError("That isn't one of the AI services SprigCast knows.")
    from sprigcast.output import keys

    keys.set_key(KEY_PREFIX + provider, " ".join(str(key or "").split()))
    log.info("chat ai: key for %s %s", provider, "kept" if str(key or "").strip() else "removed")


def _key_of(provider: str) -> str:
    from sprigcast.output import keys

    try:
        return keys.get_key(KEY_PREFIX + provider) or ""
    except Exception:  # the store can't be read here
        log.debug("chat ai: key store read failed", exc_info=True)
        return ""


def has_key(provider: str) -> bool:
    """A key is kept for this provider (never shows the key itself)."""
    return provider in PROVIDERS and bool(_key_of(provider))


def _on_their_host(url: str, provider: str) -> bool:
    """The address is that service's own (https, same host): a hosted key never goes anywhere else."""
    want = urllib.parse.urlsplit(PROVIDERS[provider]["base"])
    got = urllib.parse.urlsplit(url)
    return got.scheme == "https" and got.hostname == want.hostname and got.path.startswith(want.path)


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

    import sys

    from sprigcast.core.lang import tr

    # (Poppy 12-25) whole tr() templates, so Spanish and French show them too; tr() also says Mac or computer for PC
    card = "" if intel_mac else next((g for g in gpus if lowend.CARD_GPU.search(g)), "")
    out: dict[str, Any] = {"ok": False, "why": "", "how": "", "notes": [], "memory_gb": round(memory_gb, 1),
                           "threads": threads, "graphics": card or ("Apple chip" if apple_chip else "")}
    memory = f"{memory_gb:.0f}"
    if memory_gb < MIN_MEMORY_GB - 0.5:  # "8 GB" PCs report a little under 8
        out["why"] = tr("AI replies need at least {gb} GB of memory to run a model next to SprigCast. "
                        "This PC has {memory} GB.", gb=MIN_MEMORY_GB, memory=memory)
    elif apple_chip or card:
        out.update(ok=True, how="graphics")
        if memory_gb < CPU_MEMORY_GB - 0.5:
            out["notes"].append(tr("Keep to a small model (1B to 3B): this PC has {memory} GB of memory.",
                                   memory=memory))
    elif threads >= CPU_THREADS and memory_gb >= CPU_MEMORY_GB - 0.5 and not lowend.older_cpu(cpu):
        out.update(ok=True, how="processor")
        out["notes"].append(tr("No graphics card the runner can use, so the processor runs the model: keep the "
                               "smallest model ({model}) and expect a few seconds a reply.", model=SMALL_MODEL))
    else:
        # (Lichen b4) "an Apple chip" only on a Mac
        need = (tr("AI replies need a graphics card (or an Apple chip), or a newer processor with {threads} or more "
                   "threads and {gb} GB of memory.", threads=CPU_THREADS, gb=CPU_MEMORY_GB) if sys.platform == "darwin"
                else tr("AI replies need a graphics card, or a newer processor with {threads} or more threads and "
                        "{gb} GB of memory.", threads=CPU_THREADS, gb=CPU_MEMORY_GB))
        have = (tr("This PC has {memory} GB of memory and {threads} processor threads.", memory=memory,
                   threads=threads) if card
                else tr("This PC has {memory} GB of memory, {threads} processor threads and no graphics card the "
                        "runner can use.", memory=memory, threads=threads))
        out["why"] = f"{need} {have}"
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


def allowed(setting: dict | None = None) -> bool:
    """Your own account always can (the model runs at that service). The local runner: False only once can_run()
    said this computer can't (unknown counts as yes until it's looked at)."""
    if setting is None:
        setting = load()
    return hosted(setting) or member(setting) or SPEC.get("ok") is not False or elsewhere(setting["url"])


def runner_address(typed: str) -> str:
    """A runner's address as it's called, from how people type or paste it: "192.168.1.20:11434", with /v1 or
    /api/chat behind it, or 0.0.0.0 (what Ollama's own setting says; Windows can't call that). localhost becomes
    127.0.0.1: Windows tries IPv6 first there and waits about 2 seconds, on every question."""
    url = typed.strip()[:200]
    if url and "://" not in url:
        url = "http://" + url
    try:
        parts = urllib.parse.urlsplit(url)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        return url
    if host in ("localhost", "0.0.0.0"):
        host = "127.0.0.1"
    path = re.sub(r"/(?:v1|api)(?:/.*)?$", "", parts.path.rstrip("/"))
    return f"{parts.scheme}://{f'[{host}]' if ':' in host else host}{f':{port}' if port else ''}{path}"


def elsewhere(url: str) -> bool:
    """The runner is on another computer at home, so this one doesn't need to be able to run a model."""
    if not local(url):
        return False
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    try:
        return not ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host != "localhost"


def local(url: str) -> bool:
    """This computer or your home network only (free runners), never a paid service on the internet."""
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        return False
    if host == "localhost" or host.endswith((".local", ".lan")) or re.fullmatch(r"(?!0x)[a-z0-9_-]*[a-z_-][a-z0-9_-]*", host):
        return True  # (a name without a dot, "gaming-pc", is a computer on your network)
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def addressed(text: str, names: set[str]) -> bool:
    """The line talks to the bot: @name anywhere, the name first ("sprout, what game is this") or after a hello or a
    thank-you ("hey sprout!"), or last after a comma ("what game is this, sprout?"). A line about it doesn't."""
    low = str(text or "").lower()
    words = re.findall(r"@?[\w]+", low)
    if any(f"@{n}" in words for n in names) or bool(words and words[0].lstrip("@") in names):
        return True
    called = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True) if n)
    return bool(called and (re.match(rf"\W*(?:(?:{_HELLO})[\s,!.]+)?@?(?:{called})(?![\w'’])", low)
                            or re.search(rf",\s*(?:{called})[\s?!.]*$", low)))


_HELLO = (r"hey+|hi+|hello+|hiya|heya|yo+|sup|ok|okay|good (?:morning|afternoon|evening|night)|thanks|thank you|thx|ty|"
          r"hola|buenas|gracias|salut|bonjour|bonsoir|coucou|merci")


# What a small model says before the answer itself ("Here's a short recap:").
_LEAD_IN = re.compile(r"^(?:sure[,!.]?\s*)?(?:here(?:'s|’s| is| are)[^:\n]{0,90}|(?:[\w'’]+ ){0,2}(?:message|reply|recap|summary)):\s*",
                      re.IGNORECASE)
# The model talking about its job instead of doing it: never sent.
_MUTTER = re.compile(r"\b(?:as an ai|language model|keep the conversation going|joining in by|the last line|"
                     r"(?:my|your) instructions|without giving (?:any )?links)\b", re.IGNORECASE)


_SENTENCE_END = re.compile(r"(?<=[.!?…])(?=\s)")


# It must never say it's a person or the streamer (tried 2026-12-24: a 1B model told "you're just a bot" answered "I'm not
# a bot, I'm just the streamer"): such an answer isn't sent.
_DENIES = re.compile(r"\b(?:i['’]?m|i am)\s+(?:not\s+(?:a\s+|an\s+)?(?:bot|ai|robot)\b|(?:just\s+|actually\s+)?(?:the\s+streamer|a\s+"
                     r"(?:real\s+)?(?:human|person)\b))|\bnot\s+a\s+bot\b", re.IGNORECASE)


def tidy(words: str, most: int, limit: int) -> str:
    """The model's answer as one safe chat line: no links, no command at the start, at most `most` words. "" when it
    only talks about its job."""
    line = _LEAD_IN.sub("", " ".join(_LINK.sub("", str(words or "")).split()))
    if _MUTTER.search(line) or _DENIES.search(line):
        return ""
    line = line.lstrip("!/ ").strip().strip('"').strip()
    once: list[str] = []  # ("Sweet dreams! Sweet dreams!": a small model says a sentence twice)
    for part in _SENTENCE_END.split(line):
        if not once or not _plain(part) or not _plain(once[-1]).endswith(_plain(part)):
            once.append(part)
    line = "".join(once)
    cut = line.split()
    if len(cut) > most:
        line = " ".join(cut[:most])
        whole = _SENTENCE_END.split(line + " ")[:-1]  # the sentences that fit: an answer cut in the middle confuses
        kept = "".join(whole).strip()
        line = kept if len(kept.split()) >= 2 else line.rstrip(",;:") + "…"
    if len(line) > limit:
        kept = "".join(_SENTENCE_END.split(line[:limit] + " ")[:-1]).strip()
        line = kept if len(kept.split()) >= 2 else line[:limit]
    return line


# Asking the model -------------------------------------------------------------------------------------------

# Made the first time a model is asked, not at start: each opener builds an HTTPS context, which reads the system's
# certificates (35 ms of every start here before 0.7's AI was even opened; longer on a slow PC's cold disk).
_DIRECT = None  # a local runner: never through a proxy
_OUT = None  # a hosted service: the system's proxy settings apply


def _opener(hosted: bool):
    global _DIRECT, _OUT
    if hosted:
        if _OUT is None:
            _OUT = urllib.request.build_opener()
        return _OUT
    if _DIRECT is None:
        _DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return _DIRECT


def _headers(provider: str) -> dict[str, str]:
    """Your key for a hosted service, as it wants it. Raises AIError when none is kept."""
    if provider not in PROVIDERS:
        return {}
    key = _key_of(provider)
    if not key:
        raise AIError(f"Add your {PROVIDERS[provider]['name']} key first.")
    if provider == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    out = {"Authorization": f"Bearer {key}"}
    if provider == "openrouter":
        out["X-Title"] = "SprigCast"
    return out


def _open(request, timeout: float, provider: str = LOCAL) -> dict:
    opener = _opener(provider in PROVIDERS)
    try:
        with opener.open(request, timeout=timeout) as reply:  # local() or _on_their_host() checked by the caller
            found = json.loads(reply.read().decode("utf-8", "replace") or "{}")
    except http.client.HTTPException as exc:  # closed in the middle of its answer
        raise ConnectionError(type(exc).__name__) from exc
    if not isinstance(found, dict):
        raise ValueError("not an answer")  # noqa: TRY004 (read like any other answer that isn't one)
    return found


def _post(url: str, body: dict, timeout: float, provider: str = LOCAL) -> dict:
    headers = {"Content-Type": "application/json", **_headers(provider)}
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers=headers)
    return _open(request, timeout, provider)


def _get(url: str, timeout: float, provider: str = LOCAL) -> dict:
    return _open(urllib.request.Request(url, headers=_headers(provider)), timeout, provider)


def _checked(setting: dict, path: str) -> tuple[str, str]:
    """(url, provider) for one call, refused (AIError) when it would go anywhere it shouldn't."""
    provider = setting.get("provider") if hosted(setting) else LOCAL
    url = base_of(setting) + path
    if provider == LOCAL and not local(url):
        raise AIError("The free AI runner must be on this computer or your home network.")
    if provider != LOCAL and not _on_their_host(url, provider):
        raise AIError("That address isn't the AI service's own.")
    return url, provider


def _their_words(exc: urllib.error.HTTPError) -> str:
    """The free runner's own reason, short ("" for none)."""
    try:
        found = json.loads(exc.read(4000).decode("utf-8", "replace"))
        why = found.get("error") if isinstance(found, dict) else ""
        why = why.get("message") if isinstance(why, dict) else why
    except Exception:  # noqa: BLE001 (no body, not JSON, closed already)
        return ""
    return " ".join(str(why or "").split())[:140]


def _refused(exc: urllib.error.HTTPError, setting: dict) -> AIError:
    model = model_of(setting)
    if not hosted(setting):
        said_why = _their_words(exc)
        if "memory" in said_why.lower():
            return AIError(f"There isn't enough free memory for {model}. Close something, or pick a smaller model.")
        if exc.code == 404:
            return AIError(f"The runner doesn't have the model {model}. Download it, or pick one it has (Tools › Chat › AI).")
        return AIError(f"The AI runner said no ({exc.code})" + (f": {said_why}" if said_why else "."))
    name = PROVIDERS[setting["provider"]]["name"]
    if exc.code in (401, 403):
        return AIError(f"{name} didn't take your key. Check it, or make a new one.")
    if exc.code == 404:
        return AIError(f"Your {name} account doesn't have the model {model}. Pick one from Load Models.")
    if exc.code == 402:
        return AIError(f"{name} says your account is out of credit.")
    if exc.code == 429:
        return AIError(f"{name} says you've reached your limit for now. Try again later, or raise the cooldown.")
    return AIError(f"{name} said no ({exc.code}).")


# A free runner reads the model into memory on its first call, and drops it after a few idle minutes (user
# 2026-12-21: Test said "took longer than 12 s" on a fresh Ollama). So a model not used lately gets loaded first,
# with LOAD_S to do it, and the Time Limit only counts the answer itself.
_WARM: dict[tuple[str, str], float] = {}  # (runner address, model) -> when it last answered
_WARM_LOCK = threading.Lock()


def _timed_out(exc: BaseException) -> bool:
    return isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError)


def _is_warm(where: tuple[str, str]) -> bool:
    with _WARM_LOCK:
        return time.monotonic() - _WARM.get(where, -1e9) < WARM_FOR_S


def _mark_warm(where: tuple[str, str]) -> None:
    with _WARM_LOCK:
        _WARM[where] = time.monotonic()


def _mark_cold(where: tuple[str, str]) -> None:
    """It failed: loaded or not isn't known any more (Ollama restarted, or dropped it for another model), so the next
    question gets the time to load it again."""
    with _WARM_LOCK:
        _WARM.pop(where, None)


def warm(setting: dict, load_s: float = LOAD_S) -> bool:
    """Load the free runner's model now (a helper thread only), so the first reply doesn't wait for it. True when
    the runner said the model is loaded (Ollama's own /api/generate with no prompt, kept WARM_KEEP). Other runners
    load on the first real question instead; ask() gives that one LOAD_S. Raises AIError only when loading ran out
    of time; anything else (no runner, no such model) is left for the real question to word."""
    if hosted(setting):
        return True
    url = f"{setting['url'].rstrip('/')}/api/generate"
    if not local(url):
        return False
    where = (setting["url"].rstrip("/"), model_of(setting))
    if _is_warm(where):
        return True
    try:
        _post(url, {"model": where[1], "prompt": "", "stream": False, "keep_alive": WARM_KEEP}, load_s)
    except (urllib.error.URLError, ConnectionError, OSError, ValueError) as exc:
        if _timed_out(exc):
            raise AIError(f"{where[1]} is still loading after {int(load_s)} seconds. This computer may be too slow "
                          "for it: try a smaller model.") from exc
        return False  # not Ollama, or no such model: the question itself says why
    _mark_warm(where)
    return True


THINK_ROOM = 2000  # tokens a hosted model may spend thinking before it answers; the instructions keep the answer short


# How a free model takes its thinking, once it's known: "plain" (its runner refuses reasoning_effort), "always" (it
# thinks whatever it's told, so its answer needs THINK_ROOM). By (address, model).
_THINKS: dict[tuple[str, str], str] = {}
_THOUGHT = re.compile(r"<think(?:ing)?>.*?(?:</think(?:ing)?>|\Z)", re.IGNORECASE | re.DOTALL)


def _question(setting: dict, provider: str, system: str, line: str,
              turns: tuple[tuple[str, str], ...] = ()) -> tuple[str, dict]:
    """(path, body) of one question, the way this service takes it. The newer hosted models think first, and that
    counts against the limit (a limit sized for the answer alone came back empty), and they refuse a temperature;
    OpenAI's also refuse "max_tokens". Claude is asked through its own Messages API."""
    # (3 tokens a word: with 2 a lively answer, with an emoji or a name, ran out in the middle of a sentence)
    model, tokens = model_of(setting), max(48, setting["max_words"] * 3)
    ask_line = {"role": "user", "content": line}
    before = [{"role": role, "content": said} for theirs, mine in turns
              for role, said in (("user", theirs), ("assistant", mine))]  # what the two of you said just before
    if provider == "anthropic":
        body = {"model": model, "max_tokens": tokens + THINK_ROOM, "system": system, "messages": [*before, ask_line]}
        if model == PROVIDERS["anthropic"]["model"]:
            body["output_config"] = {"effort": "low"}  # quick chat answers (older Claude models don't take it)
        return "/messages", body
    body = {"model": model, "stream": False, "messages": [{"role": "system", "content": system}, *before, ask_line]}
    if provider == LOCAL:
        body.update(temperature=0.8, max_tokens=tokens)
        thinks = _THINKS.get((setting["url"], model), "")
        if thinks != "plain":
            body["reasoning_effort"] = "none"  # a model that thinks first (Qwen 3) answers right away
        if thinks == "always":
            body["max_tokens"] = tokens + THINK_ROOM
    else:
        body["max_completion_tokens" if provider == "openai" else "max_tokens"] = tokens + THINK_ROOM
    return "/chat/completions", body


def _answer(found: dict, provider: str) -> str:
    if provider == "anthropic":  # thinking blocks can come first; a declined question has no text
        return "".join(str(b.get("text") or "") for b in found.get("content") or []
                       if isinstance(b, dict) and b.get("type") == "text")
    choices = found.get("choices") or [{}]
    words = str(((choices[0] or {}).get("message") or {}).get("content") or "")
    if "</think" in words.lower() and "<think" not in words.lower():  # (its first tag is part of the question)
        words = re.split(r"</think(?:ing)?>", words, flags=re.IGNORECASE)[-1]
    return _THOUGHT.sub("", words).strip()


def _cut_short(found: dict) -> bool:
    """It ran out of room before it answered: all of it went to thinking."""
    choice = (found.get("choices") or [{}])[0] or {}
    return choice.get("finish_reason") == "length" and not _answer(found, LOCAL)


def ask(setting: dict, system: str, user_line: str, most: int = 400, kind: str = "reply",
        load_s: float = LOAD_S, turns: tuple[tuple[str, str], ...] = ()) -> str:
    """One answer from the model (a helper thread only). Raises AIError worded for you. kind: what SlothBloom AI
    counts it as (reply, summary or notes). load_s: how long a free runner may take to load the model first. turns:
    (their line, your answer) said just before, oldest first, so "why though" means something."""
    if member(setting):
        from sprigcast import slothbloom_ai

        earlier = "".join(f"{theirs}\nYou answered: {mine}\n" for theirs, mine in turns)  # (it takes one text)
        text = (f"Earlier:\n{earlier}\nNow:\n" if earlier else "") + user_line[-most:]
        return slothbloom_ai.ask(kind, system, text, setting["max_words"], float(setting["timeout_s"]))
    provider = setting["provider"] if hosted(setting) else LOCAL
    line = user_line[-most:]
    path, body = _question(setting, provider, system, line, turns)
    url, provider = _checked(setting, path)
    wait = float(setting["timeout_s"])
    where = (str(setting.get("url", "")).rstrip("/"), model_of(setting))
    loading = provider == LOCAL and not _is_warm(where) and not warm(setting, load_s)
    if loading:
        wait = max(wait, load_s)  # this runner loads the model on this question
    try:
        try:
            found = _post(url, body, wait, provider)
        except urllib.error.HTTPError as exc:
            if provider != LOCAL or exc.code not in (400, 422) or "reasoning_effort" not in body:
                raise
            _THINKS[(setting["url"], where[1])] = "plain"  # an older runner that doesn't know the word
            found = _post(url, _question(setting, provider, system, line, turns)[1], wait, provider)
        if provider == LOCAL and _cut_short(found) and _THINKS.get((setting["url"], where[1])) is None:
            _THINKS[(setting["url"], where[1])] = "always"
            found = _post(url, _question(setting, provider, system, line, turns)[1], wait, provider)
    except urllib.error.HTTPError as exc:
        _mark_cold(where)
        raise _refused(exc, setting) from exc
    except (urllib.error.URLError, ConnectionError, OSError) as exc:
        _mark_cold(where)
        if _timed_out(exc):
            if loading:
                raise AIError(f"{where[1]} is still loading after {int(load_s)} seconds. This computer may be too "
                              "slow for it: try a smaller model.") from exc
            raise AIError(f"The model took longer than {setting['timeout_s']} seconds to answer. Raise the Time "
                          "Limit, or try a smaller model.") from exc
        if provider != LOCAL:
            raise AIError(f"{PROVIDERS[provider]['name']} couldn't be reached. Is the internet on?") from exc
        raise AIError("No AI runner answered there. Is Ollama (or your runner) open?") from exc
    except ValueError as exc:
        raise AIError("The AI runner's answer couldn't be read.") from exc
    if provider == LOCAL:
        _mark_warm(where)
    return _answer(found, provider)


def pull(setting: dict, on_progress=None, cancelled: threading.Event | None = None) -> None:
    """Have Ollama download setting["model"], so nobody needs a terminal. on_progress(share 0 to 1, or None while it
    isn't known). Raises AIError; "" when cancelled (what's downloaded is kept, and goes on from there next time).
    A helper thread only."""
    url, model = f"{runner_address(setting['url'])}/api/pull", setting["model"]
    if not local(url):
        raise AIError("Use an address on this computer or your home network.")
    request = urllib.request.Request(url, data=json.dumps({"model": model, "stream": True}).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
    parts: dict[str, tuple[int, int]] = {}
    try:
        with _opener(False).open(request, timeout=PULL_QUIET_S) as reply:
            for row in reply:
                if cancelled is not None and cancelled.is_set():
                    raise AIError("")
                step = json.loads(row or b"{}")
                if step.get("error"):
                    raise AIError(_pull_words(str(step["error"]), model))
                if step.get("status") == "success":
                    log.info("chat ai: model downloaded")
                    return
                if step.get("total"):
                    parts[str(step.get("digest"))] = (int(step.get("completed") or 0), int(step["total"]))
                if on_progress is not None:
                    whole = sum(total for _done, total in parts.values())
                    on_progress(sum(done for done, _total in parts.values()) / whole if whole else None)
    except urllib.error.HTTPError as exc:
        if exc.code == 404 and not _their_words(exc):
            raise AIError("Only Ollama can download a model from here. In other runners, download it there.") from exc
        raise AIError(_pull_words("", model)) from exc
    except (urllib.error.URLError, ConnectionError, OSError, ValueError, http.client.HTTPException) as exc:
        if isinstance(exc, urllib.error.URLError) and not _timed_out(exc):
            raise AIError("No AI runner answered there. Is Ollama (or your runner) open?") from exc
        raise AIError("The download stopped. Press Download again to go on from there.") from exc
    raise AIError("The download stopped. Press Download again to go on from there.")


PULL_QUIET_S = 120.0  # no word from Ollama for this long: the download is stuck


def _pull_words(why: str, model: str) -> str:
    low = why.lower()
    if "does not exist" in low or "not found" in low:
        return f"Ollama has no model called {model}. Check the name."
    if "space" in low:
        return "There isn't enough free disk space for this model."
    return f"Ollama couldn't download {model}. Is the internet on?"


def models(where: str | dict, timeout: float = 6.0) -> list[str]:
    """The models there (OpenAI-style /models): the local runner's at an address, or, given a setting with a provider,
    the ones your account has. Raises AIError. A helper thread only."""
    setting = dict(where) if isinstance(where, dict) else {"provider": LOCAL, "url": runner_address(str(where))}
    if not hosted(setting) and not local(setting.get("url", "")):
        raise AIError("Use an address on this computer or your home network.")
    url, provider = _checked(setting, "/models")
    try:
        found = _get(url, timeout, provider)
    except urllib.error.HTTPError as exc:
        raise _refused(exc, {**setting, "accounts": {provider: {"model": ""}}, "model": ""}) from exc
    except (urllib.error.URLError, ConnectionError, OSError, ValueError) as exc:
        if provider != LOCAL:
            raise AIError(f"{PROVIDERS[provider]['name']} couldn't be reached. Is the internet on?") from exc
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
    """Your persona, then how to talk in chat (STYLE), for everything the model says. `bot`: what it's called when it
    has no Name of its own. A Name the persona doesn't use is said after it."""
    name, persona = setting.get("name") or "", setting["persona"]
    told = f" Your name is {name}." if name and "{bot}" not in persona and name.lower() not in persona.lower() else ""
    return persona.replace("{bot}", name or bot or "the bot").replace("{channel}", channel or "this") + told + STYLE


# What a reply knows of the moment (user 2026-12-24: answers "sound confusing at times"). Each one used to see only its
# own line: not the chat it was said in, nor what the bot had just answered that viewer.

AROUND_S = 180.0  # chat this fresh is "just now"
AROUND_LINES = 6
TALK_S = 600.0  # an answer this old isn't the same conversation any more
TALK_TURNS = 2
_TALK: dict[str, collections.deque] = {}  # viewer key -> (time.monotonic(), their line, the bot's answer)
_SMALL_TAG = re.compile(r"(?<![a-z\d.])(?:0?\.\d+|1(?:\.\d+)?|2)b\b|\b(?:tiny|mini|nano|smol)\b", re.IGNORECASE)


def follows_chat(setting: dict) -> bool:
    """The model is big enough to be shown the chat around a line. A 1B or 2B one (by its name) answered whoever spoke
    last in it instead of the viewer who asked (tried 2026-12-24)."""
    return hosted(setting) or member(setting) or not _SMALL_TAG.search(model_of(setting))


def around(skip: tuple[str, str] = ("", ""), now: float | None = None) -> list[str]:
    """Chat just now as "name: words", oldest first, without the line being answered (skip: its user and text)."""
    now = time.time() if now is None else now
    lines = [(user, text) for at, _platform, user, text in RECENT if now - at <= AROUND_S]
    if skip in lines:
        lines.reverse()
        lines.remove(skip)  # (the newest one like it)
        lines.reverse()
    return [f"{user}: {text[:160]}" for user, text in lines[-AROUND_LINES:]]


def reply_line(setting: dict, who: str, text: str, fact: str = "") -> str:
    """What the model is asked for one viewer's line: the chat around it (when it can follow one), then the line."""
    seen = around((str(who)[:40], " ".join(_LINK.sub("", text).split())[:300])) if follows_chat(setting) else []
    out = ("Chat just now:\n" + "\n".join(seen) + "\n\n" if seen else "") + f"{who} says to you: {text[:300]}"
    out += f"\n(The true answer: {fact})" if fact else ""
    return out + (f"\nYour reply to {who}:" if seen else "")


def talked(viewer: str, theirs: str, mine: str) -> None:
    """The bot answered this viewer: kept (in memory only) so their next line follows on from it."""
    turns = _TALK.setdefault(viewer, collections.deque(maxlen=TALK_TURNS))
    turns.append((time.monotonic(), theirs[:300], mine[:400]))
    if len(_TALK) > 500:
        _TALK.pop(next(iter(_TALK)))


def talk_with(viewer: str, name: str) -> tuple[tuple[str, str], ...]:
    """(their line, the bot's answer) from the last TALK_S, oldest first."""
    since = time.monotonic() - TALK_S
    return tuple((f"{name} says to you: {theirs}", mine) for at, theirs, mine in _TALK.get(viewer, ()) if at >= since)


# One at a time ----------------------------------------------------------------------------------------------

class _Gate:
    def __init__(self):
        self.lock = threading.Lock()
        self.busy = False
        self.brief = False  # busy only with a Chat Bot message (own_words): a viewer's question waits its turn
        self.last = -1e9
        self.viewer: dict[str, float] = {}

    def take(self, viewer: str, now: float, cooldown: float) -> bool | str:
        """True: it's your turn. "wait": yours is next, wait_take() for it on the helper thread. False: not now."""
        with self.lock:
            waits = self.busy and self.brief
            if (self.busy and not waits) or now - self.last < GAP_S or now - self.viewer.get(viewer, -1e9) < cooldown:
                return False
            self.busy, self.last = True, now
            self.viewer[viewer] = now
            if len(self.viewer) > 2000:
                self.viewer.pop(next(iter(self.viewer)))
            return "wait" if waits else True

    def done(self) -> None:
        with self.lock:
            self.busy = self.brief = False

    def wait_take(self, wait_s: float, brief: bool = False) -> bool:
        """For a summary or learning: the next free turn within wait_s (no cooldowns), else False."""
        end = time.monotonic() + wait_s
        while True:
            with self.lock:
                if not self.busy:
                    self.busy, self.brief = True, brief
                    return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.25)



GATE = _Gate()


GATE_WAIT_S = 20.0


# How the last reply went, for the window ("" why = it answered); never chat words or names.
LAST: dict[str, Any] = {}


def went(why: str = "") -> None:
    LAST.update(at=time.time(), why=why)


# What the bot said lately. With no bot account its lines go out as your own account, and chat shows them back:
# those must not be summed up or learned from as if you had typed them (with My Own Account off in the Ignore List).
_SAID: collections.deque = collections.deque(maxlen=20)


def _plain(text: Any) -> str:
    return " ".join(re.findall(r"\w+", str(text or "").lower()))


def said(text: str) -> None:
    _SAID.append(_plain(text))


def is_echo(text: str) -> bool:
    return _plain(text) in _SAID


# What chat said (in memory only) ----------------------------------------------------------------------------

RECENT_MAX = 600
RECENT: collections.deque = collections.deque(maxlen=RECENT_MAX)  # (time.time(), platform, user, text)
_UNLEARNED = [0]  # lines heard since the model last learned from chat


def hear(message, at: float | None = None) -> None:
    """A chat line (the Chat Bot's once-a-second look, only while AI replies are on). Never written anywhere."""
    if getattr(message, "notice", False) or getattr(message, "ignored", ""):
        return
    if is_echo(getattr(message, "text", "")):
        return
    text = " ".join(_LINK.sub("", str(getattr(message, "text", "") or "")).split())[:300]
    if text:
        RECENT.append((at if at is not None else time.time(), message.platform, str(message.user)[:40], text))
        _UNLEARNED[0] += 1
        _AUTO_HEARD[0] += 1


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


# Said again after the chat: a small model that reads the chat last goes on writing the chat instead of summing it up.
CHAT_THEN = "The chat:\n{chat}\n(end of the chat)\n\n{task}"
SUMMARY_TASK = ("Sum it up now in 3 to 5 lines. Start each line with '- ' and say one real thing from this chat in it, such "
                "as '- Fern thinks the boss is hard'.")
RECAP_TASK = "Tell someone who just came in what's going on, in one or two short sentences. Don't write more chat."
LEARN_TASK = "Write the facts worth remembering now, one per line starting with '- ', or NONE."


def _points(words: str, most: int = 5) -> list[str]:
    """The points of a summary, without what the model wrote around them."""
    lines = [line.strip() for line in _LINK.sub("", words).replace("**", "").splitlines() if line.strip()]
    found = ["- " + _POINT.sub("", line).strip() for line in lines if _POINT.match(line)]
    return found[:most] or [line for line in lines if not _LEAD_IN.fullmatch(line)]


def _still_asked(minutes: float, names: set[str], most: int = 2) -> list[str]:
    """The newest questions chat asked, word for word: a small free model mixes up who asked what."""
    since, found = time.time() - minutes * 60, []
    for at, _platform, user, text in reversed(RECENT):
        if at < since or len(found) >= most:
            break
        if text.endswith("?") and len(text.split()) >= 3 and not addressed(text, names) and \
                not any(_same(text, old) for _user, old in found):
            found.append((user, text))
    return [f'- {user} asked: "{text}"' for user, text in reversed(found)]


def summarize(minutes: float = 30, bot: str = "the bot", channel: str = "this") -> dict[str, Any]:
    """Tools > AI's Chat Summary: {"ok", "summary", "why", "lines"}. A helper thread only."""
    if not on():
        return {"ok": False, "summary": "", "lines": 0,
                "why": "Turn on AI Replies first. The AI only reads chat while it's on."}
    lines = transcript(minutes)
    if len(lines) < 3:
        return {"ok": False, "summary": "", "why": "Chat hasn't said enough yet to sum up.", "lines": len(lines)}
    setting = load()
    ask_words = SUMMARY_ASK.format(minutes=int(minutes), channel=channel or "this")
    try:
        words = _long_ask(setting, ask_words, lines, SUMMARY_TASK, 400, "summary")
    except AIError as exc:
        return {"ok": False, "summary": "", "why": str(exc), "lines": len(lines)}
    points = _points(words)
    if points and not (hosted(setting) or member(setting)):
        asked = _still_asked(minutes, {bot.lower(), *setting["names"], *([setting["name"].lower()] if setting["name"] else [])})
        points = points[:5 - len(asked)] + asked
    summary = "\n".join(points)[:2000]
    return {"ok": bool(summary), "summary": summary, "why": "" if summary else "The model answered with nothing.",
            "lines": len(lines)}


# By itself (user 2026-12-22 "it does not do the recap automatically after 30"): every auto.minutes the model sums up
# that much chat for you, and, only when you turn it on, posts a one-line recap in chat.

AUTO: dict[str, Any] = {}  # the last one: {"summary", "lines", "minutes", "at"}, or {"why", "at"} when it failed
AUTO_LINES = 5  # fewer new lines than this: nothing to sum up, so it waits
_AUTO_FROM: list[float | None] = [None]  # time.monotonic() of the last one (or of the first look)
_AUTO_HEARD = [0]  # lines heard since the last one


def auto_wanted(now: float) -> bool:
    """Time for a summary by itself (the Chat Bot's tick, only while AI replies are on)."""
    setting = load()["auto"]
    if not setting["enabled"]:
        _AUTO_FROM[0] = None
        return False
    if _AUTO_FROM[0] is None:
        _AUTO_FROM[0], _AUTO_HEARD[0] = now, 0
        return False
    if now - _AUTO_FROM[0] < setting["minutes"] * 60 or _AUTO_HEARD[0] < AUTO_LINES or GATE.busy:
        return False
    _AUTO_FROM[0], _AUTO_HEARD[0] = now, 0
    return True


def auto_summary(bot: str = "the bot", channel: str = "this") -> bool:
    """Make it and keep it in AUTO for the window. A helper thread only."""
    minutes = load()["auto"]["minutes"]
    found = summarize(minutes, bot, channel)
    AUTO.clear()
    if found["ok"]:
        AUTO.update(summary=found["summary"], lines=found["lines"], minutes=minutes, at=time.time())
    else:
        AUTO.update(why=found["why"], at=time.time())
    log.info("chat ai: summary by itself %s", "made" if found["ok"] else f"not made ({found['why']})")
    return found["ok"]


def recap_line(limit: int, channel: str = "this") -> str:
    """!recap's answer for chat, one safe line, "" if chat said too little or the model failed. A helper thread."""
    lines = transcript(20)
    if len(lines) < 5:
        return ""
    setting = load()
    try:
        words = _long_ask(setting, RECAP_ASK.format(channel=channel or "this"), lines, RECAP_TASK, 80,
                          "reply")
    except AIError as exc:
        log.info("chat ai: no recap (%s)", exc)
        return ""
    return tidy(words, 45, limit)


# Join In -----------------------------------------------------------------------------------------------------------

JOIN_LINES = 3  # new lines from viewers since the last time: it never talks to an empty chat, or to itself
JOIN_FRESH_S = 120.0  # it answers only something just said
SKIP = "SKIP"
JOIN_ANSWER = (" Nobody asked you, you are joining in by yourself. Reply to the last line, from {user}, like a regular "
               "in chat would: a real answer if it's a question, otherwise a short reaction, and a short question back "
               "when it fits. Never argue, tease or give advice about health or money. If the line is private, sad, "
               f"an argument, or doesn't need a reply, write only {SKIP}.")
JOIN_ASK = (" Nobody asked you, you are joining in by yourself. Ask everyone in chat one short, friendly, open "
            "question that fits what they are talking about and is easy to answer. Nothing personal, no politics or "
            f"religion. If it's a bad moment for that, write only {SKIP}.")
_JOIN: dict[str, float | None] = {"due": None, "from": 0.0}  # time.monotonic() of the next one; when it last joined


def join_reset() -> None:
    _JOIN.update({"due": None, "from": 0.0})


def join_wanted(now: float) -> bool:
    """Time to join in (the Chat Bot's tick, only while live with AI replies on). Each wait is a random one around
    join.minutes, so it never feels like a timer."""
    setting = load()
    join = setting["join"]
    if not join["enabled"] or not (join["answers"] or join["asks"]):
        _JOIN["due"] = None
        return False
    if _JOIN["due"] is None or _JOIN["due"] - now > join["minutes"] * 60 * 1.4:  # (just on, or now more often)
        _join_later(now, join["minutes"])
        return False
    if now < _JOIN["due"] or GATE.busy:
        return False
    if member(setting):
        from sprigcast import slothbloom_ai

        if not slothbloom_ai.room_to_join():
            _join_later(now, join["minutes"])
            return False
    return sum(1 for line in RECENT if line[0] > _JOIN["from"]) >= JOIN_LINES


def _join_later(now: float, minutes: int) -> None:
    _JOIN["due"] = now + minutes * 60 * random.uniform(0.6, 1.4)


def join_pick(now: float, skip: set[str], names: set[str]) -> tuple[str, str, str, str] | None:
    """What to join in with, taking this turn: ("answer", platform, user, line), ("ask", "", "", ""), or None when
    nothing just said fits. skip: names never answered (bots and you); names: the bot's own (a line that talks to it
    already gets its AI reply)."""
    join = load()["join"]
    lately = time.time() - JOIN_FRESH_S
    fits = [(platform, user, text) for at, platform, user, text in RECENT
            if not _COMMAND.search(text) and (platform, user, text) not in _HANDLED and at > max(lately, _JOIN["from"]) and user.lower() not in skip and not text.startswith(("!", "/"))
            and len(re.findall(r"\w+", text)) >= 3 and not addressed(text, names) and not _PRIVATE.search(text)]
    answer = join["answers"] and fits and (not join["asks"] or random.random() < 0.7)
    if not answer and not join["asks"]:
        return None
    _JOIN["from"] = time.time()
    _join_later(now, join["minutes"])
    return ("answer", *random.choice(fits)) if answer else ("ask", "", "", "")


_COMMAND = re.compile(r"(?:^|\s)!\w")  # "gg !lurk": the Chat Bot's or a plugin's
_HANDLED: collections.deque = collections.deque(maxlen=100)  # (platform, user, text) the Chat Bot already spoke to


def handled(message) -> None:
    """The Chat Bot answered this line or said hello to it: Join In leaves it alone, so nobody hears from it twice."""
    text = " ".join(_LINK.sub("", str(getattr(message, "text", "") or "")).split())[:300]  # (as hear() keeps it)
    _HANDLED.append((message.platform, str(message.user)[:40], text))


def join_line(setting: dict, system: str, pick: tuple[str, str, str, str], limit: int) -> str:
    """The words to say, "" when the model would rather not. A helper thread only; raises AIError."""
    what, _platform, user, text = pick
    # (reminded of SKIP last, a small free model says it nearly every time: it's only told in the instructions)
    skip = f", or {SKIP}" if hosted(setting) or member(setting) else ""
    lines = transcript(10, most_chars=1200)
    if what == "answer":
        system += JOIN_ANSWER.format(user=user)
        lines = [line for line in lines if line != f"{user}: {text}"] + [f"{user}: {text}"]
        task = f"{user} just wrote: {text}\nWrite only your reply to {user}{skip}."
    else:
        system += JOIN_ASK
        task = f"Write only your question for everyone in chat{skip}."
    words = ask(setting, system, CHAT_THEN.format(chat="\n".join(lines), task=task), most=2400)
    speaker, _colon, rest = words.strip().partition(":")  # ("Fern: what..." or its own name: it goes on writing chat)
    if rest.strip() and len(speaker.split()) == 1:
        words = rest
    if _copied(words, [text]):
        return ""  # it only said their line back
    if re.search(rf"\b{SKIP}\b", words) or re.match(r"\W*skip", words, re.IGNORECASE):
        return ""
    return tidy(words, setting["max_words"], limit)


# Take Over From the Chat Bot --------------------------------------------------------------------------------------------------

VOICE_WAIT_S = 6.0  # for its turn; and the model, if it isn't loaded, gets VOICE_LOAD_S: a hello can't be minutes late
VOICE_LOAD_S = 15.0
VOICE_MOST = 3  # messages being worded at once: a rush of new chatters gets your own words for the rest
VOICE_ASK = (" Right now you are posting one message in chat, in your own words. For example, \"Thanks for the 3 gifts, "
             "Ada!\" could become \"Ada, 3 gifts? You just made everyone's day!\" Be {mood}. Never guess whether "
             "someone is a he or a she, and never make up anything that isn't written here. Answer with only the new "
             "message, one or two short sentences.")
VOICE_LINE = "Say this in a new way: {words}\nIt must have, exactly as written: {keep}"
# A free model is small (the one tried, 1B, lost a name or a number in half of its rewrites, 2026-12-22): it adds a line
# of its own after your message instead, so the message itself is always right.
ADD_ASK = (" You just posted this in chat: \"{words}\" Now add one more short, warm sentence for {who}, at most 10 words, "
           "like \"So happy you're here!\", \"You just made my day!\" or \"Grab a snack and get comfy!\" Be {mood}. Don't "
           "repeat the message, don't say anyone's name, no numbers, and never mention the past or anything that isn't "
           "in the message. Answer with only that sentence.")
ADD_WORDS = 16
# A different push each time: a small model left alone words the same message the same way over and over.
MOODS = ("warm and cozy", "playful", "excited", "short and sweet", "a little silly", "calm and kind", "cheerful",
         "like greeting an old friend", "bright and bouncy")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_GUESSED = re.compile(r"\b(?:he|she|him|her|his|hers|himself|herself)\b", re.IGNORECASE)
VOICE_ABOUT = ("follow", "raid", "level", "gift", "month", "welcome back")  # what a message is about stays in it
_VOICED: collections.deque = collections.deque(maxlen=12)  # what it said lately, without names and numbers
_VOICE_LOCK = threading.Lock()
_VOICING = [0]


def voice_wants(kind: str, platform: str) -> bool:
    """This Chat Bot message is worded by the model there (never a kind that isn't in VOICE: it goes out as it is)."""
    setting = load()
    return bool(setting["enabled"] and setting["voice"]["enabled"] and setting["voice"].get(kind, False)
                and platform in setting["places"] and allowed(setting))


def sure(words: str, fact: str, must: tuple[str, ...]) -> str:
    """An answer to something the Chat Bot knows for certain (your level, the game, a command): the model's words when
    they have it right, else the plain fact. A small model told "level 12" said "level 10" (tried 2026-12-22)."""
    low = words.lower()
    right = bool(words) and all(m.lower() in low for m in must) and _numbers(words) <= _numbers(fact)
    return words if right else fact


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER.findall(text)}


def voiced_right(said: str, words: str, keep: tuple[str, ...], extra: str = "") -> bool:
    """The model's wording says what the message says: every name and title, every number, and no number of its own."""
    low = said.lower()
    if not said or any(k.lower() not in low for k in keep if k):
        return False
    if _GUESSED.search(said) and not _GUESSED.search(f"{words} {extra}"):
        return False  # nobody told it whether they're a he or a she
    if any(word in words.lower() and word not in low for word in VOICE_ABOUT):
        return False  # a thank-you for a follow that never says "follow"
    names = " ".join(keep)
    return (_numbers(words) - _numbers(names) <= _numbers(said) <= _numbers(f"{words} {names} {extra}"))


def _bare(said: str, keep: tuple[str, ...]) -> set[str]:
    low = said.lower()
    for name in keep:
        low = low.replace(name.lower(), " ") if name else low
    return set(re.findall(r"[^\W\d_]+", low))


def _heard_before(words: set[str]) -> bool:
    return any(len(words & old) / max(1, len(words | old)) > 0.7 for old in _VOICED)


def own_words(setting: dict, system: str, words: str, keep: tuple[str, ...] = (), about: str = "", line: str = "",
              limit: int = 400, to: str = "") -> str:
    """`words` said the model's own way, "" to send them as they are (busy, slow, or it got something wrong). keep:
    the names and titles that must stay; about: more that's true; line: what the viewer wrote; to:
    who it's said to, when that isn't keep[0]. A helper thread only."""
    if member(setting):
        from sprigcast import slothbloom_ai

        if not slothbloom_ai.room_to_join():
            return ""  # the last of the month answers viewers who ask
    with _VOICE_LOCK:
        if _VOICING[0] >= VOICE_MOST:
            return ""
        _VOICING[0] += 1
    alone = not (hosted(setting) or member(setting))  # one free runner: one question at a time
    mine = False
    try:
        mine = alone and GATE.wait_take(VOICE_WAIT_S, brief=True)
        if alone and not mine:
            return ""
        return _voiced(setting, system, words, tuple(k for k in keep if k), about, line, limit, to)
    except AIError as exc:
        log.info("chat ai: sent as written (%s)", exc)
        return ""
    finally:
        if mine:
            GATE.done()
        with _VOICE_LOCK:
            _VOICING[0] -= 1


def _voiced(setting, system, words, keep, about, line, limit, to) -> str:
    links = [m.group(0) for m in _LINK.finditer(words) if m.group(0) not in " ".join(keep)]
    line = "" if not line or _PRIVATE.search(line) else _LINK.sub("", line)[:200]
    kept = ", ".join([*keep, *sorted(_numbers(words) - _numbers(" ".join(keep)))]) or "nothing"
    facts = f" True and fine to use: {about}" if about else ""
    task = (f"{keep[0] if keep else 'They'} just wrote in chat: {line}\n" if line else "") + VOICE_LINE.format(
        words=_LINK.sub("", words), keep=kept)
    started = time.monotonic()
    if not (hosted(setting) or member(setting)):
        return _added(setting, system + facts, words, keep, line, limit, to)
    for _go in range(2):
        asked = system + facts + VOICE_ASK.format(mood=random.choice(MOODS))
        said = tidy(ask(setting, asked, task, most=900, load_s=VOICE_LOAD_S), max(setting["max_words"], 30),
                    limit - sum(len(x) + 1 for x in links))
        said = said.strip('" ')
        bare = _bare(said, keep)
        if voiced_right(said, words, keep, f"{about} {line}") and not _heard_before(bare):
            _VOICED.append(bare)
            return " ".join([said, *links])
        if time.monotonic() - started > VOICE_WAIT_S:
            break
    log.info("chat ai: sent as written (the model's wording left something out, or was the same as before)")
    return ""


def _added(setting, system, words, keep, line, limit, to) -> str:
    """Your message as it is, and one line of the model's own after it."""
    who = to or (keep[0] if keep else "them")
    task = f"{who} just wrote in chat: {line}\nYour extra sentence:" if line else "Your extra sentence:"
    for _go in range(2):
        asked = system + ADD_ASK.format(words=words, who=who, mood=random.choice(MOODS))
        more = tidy(ask(setting, asked, task, most=900, load_s=VOICE_LOAD_S), 40, 200).strip('" ')
        more = re.split(r"(?<=[.!?])\s", more)[0]
        bare = _bare(more, keep)
        if (len(bare) >= 4 and len(more.split()) <= ADD_WORDS and not more.endswith("…") and not _numbers(more)
                and not _GUESSED.search(more) and "message" not in bare and not any(k.lower() in more.lower() for k in keep)
                and len(bare & _bare(words, keep)) / len(bare) < 0.6 and not _heard_before(bare)
                and len(words) + len(more) < limit):
            _VOICED.append(bare)
            return f"{words} {more}"
    return ""


def _long_ask(setting: dict, system: str, lines: list[str], task: str, tokens: int, kind: str) -> str:
    """Ask with a chat transcript, waiting its turn; summaries get longer than a reply (up to 90 s)."""
    if not GATE.wait_take(GATE_WAIT_S):
        raise AIError("The AI is busy answering chat. Try again in a moment.")
    try:
        roomy = {**setting, "timeout_s": max(int(setting.get("timeout_s", 12)), 90), "max_words": tokens // 2}
        return ask(roomy, system, CHAT_THEN.format(chat="\n".join(lines), task=task), most=8000, kind=kind)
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
LEARN_FEWEST = 20  # or, in a quiet chat, after this many once LEARN_WAIT_S has passed
LEARN_WAIT_S = 1800.0
LEARN_RETRY_S = 300.0  # the model didn't answer: the lines still count, and it tries again after this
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
    _rewrite(path)
    log.info("chat ai: memory trimmed to %d notes", len(_MEM))


def _rewrite(path) -> None:
    spare = path.with_suffix(".tmp")
    with open(spare, "w", encoding="utf-8") as file:
        file.writelines(_line(n) for n in _MEM)
    spare.replace(path)


def forget_old(place: str, before: float) -> int:
    """Notes about viewers of a place from before then go (youtube_names.py: YouTube lets apps keep a viewer's name
    for 30 days). Notes about the channel stay. How many went; the file is written only when some did."""
    with _MEM_LOCK:
        notes = _mem()
        keep = [n for n in notes if not (n["about"].startswith(place + ":") and n["at"] < before)]
        gone = len(notes) - len(keep)
        if gone:
            notes[:] = keep
            path = _memory_path()
            if path is not None:
                _rewrite(path)
            log.info("chat ai: %d old notes about viewers went", gone)
        return gone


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


def _copied(text: str, lines: list[str]) -> bool:
    """`text` is one of `lines` said again (a small model does that)."""
    mine = set(re.findall(r"\w+", text.lower()))
    for line in lines:
        theirs = set(re.findall(r"\w+", line.lower()))
        if mine and len(mine & theirs) / len(mine | theirs) > 0.7:
            return True
    return False


def _from_chat(note: str, said_here: set[str]) -> bool:
    """At least half of the note's longer words were said in chat: a small model makes "facts" up."""
    words = set(re.findall(r"\w{4,}", note.lower()))
    return bool(words) and len(words & said_here) / len(words) >= 0.5


def notes_for(viewer: str = "") -> str:
    """What the model remembers, for a reply's instructions: the channel's newest notes, then this viewer's."""
    with _MEM_LOCK:
        notes = list(reversed(_mem()))
    channel = [n["text"] for n in notes if not n["about"]][:CHANNEL_NOTES]
    theirs = [n["text"] for n in notes if viewer and n["about"] == viewer.lower()][:VIEWER_NOTES]
    out = ""
    if channel:
        out += " Things you remember about this stream, only for when they fit: " + " ".join(f"- {t}" for t in channel)
    if theirs:
        out += " And about the viewer talking to you: " + " ".join(f"- {t}" for t in theirs)
    return out


_POINT = re.compile(r"(?:[-*•]+|\d{1,2}[.)])\s*")  # "- ", "* " or "1. " (small models number their points)
LEARN_ASK = ("Here is recent chat from {channel}'s live stream. Write up to 5 short lasting facts worth remembering "
             "for future streams: running jokes, what the stream is about, what regular viewers like or do. One per "
             "line starting with '- '. When a fact is about one viewer, start it with their name and a colon. Never "
             "write private details (real names, where someone lives, age, health, phone numbers, e-mails) and "
             "nothing unkind. If nothing is worth keeping, write NONE.")


_LEARN_FROM: list[float | None] = [None]  # time.monotonic() of the last time it learned (or of the first look)
_LEARN_NOT_BEFORE = [-1e9]


def learn_wanted(now: float | None = None) -> bool:
    """Enough new chat to learn from, AI on with learning, and the model free right now (the Chat Bot's tick)."""
    now = time.monotonic() if now is None else now
    if _LEARN_FROM[0] is None:
        _LEARN_FROM[0] = now
    lines = _UNLEARNED[0]
    enough = lines >= LEARN_EVERY or (lines >= LEARN_FEWEST and now - _LEARN_FROM[0] >= LEARN_WAIT_S)
    if not enough or GATE.busy or now < _LEARN_NOT_BEFORE[0]:
        return False
    setting = load()
    return bool(setting["enabled"] and setting["learn"]) and allowed(setting)


def learn(channel: str = "this") -> list[dict[str, Any]]:
    """Ask the model what's worth remembering from the newest chat, and keep it. A helper thread only."""
    count, _UNLEARNED[0] = _UNLEARNED[0], 0
    _LEARN_FROM[0] = time.monotonic()
    lines = transcript()[-max(count, 20):]
    if len(lines) < 20:
        return []
    users = {}
    for _at, platform, user, _text in RECENT:
        users[user.lower()] = f"{platform}:{user.lower()}"
    try:
        words = _long_ask(load(), LEARN_ASK.format(channel=channel or "this"), lines, LEARN_TASK, 200, "notes")
    except AIError as exc:
        log.info("chat ai: didn't learn (%s)", exc)
        _UNLEARNED[0] += count
        _LEARN_NOT_BEFORE[0] = time.monotonic() + LEARN_RETRY_S
        return []
    kept, small = [], not (hosted(load()) or member(load()))
    said_here = set(re.findall(r"\w{4,}", " ".join(lines).lower()))
    for line in words.splitlines():
        line = line.strip()
        if not _POINT.match(line) or "NONE" in line:
            continue
        line = _POINT.sub("", line).replace("**", "").strip()
        about = ""
        name, _colon, rest = line.partition(":")
        if rest and name.strip().lstrip("@").lower() in users:
            about, line = users[name.strip().lstrip("@").lower()], rest.strip()
        elif (first := re.match(r"@?(\w+)", line)) and first.group(1).lower() in users:  # "Fern likes...", "Fern's..."
            about = users[first.group(1).lower()]
            if re.match(r"@?\w+['’]s [\w ]{1,24}$", name) and rest.strip():
                line = rest.strip()  # ("Fern's Favorite: Fern likes...")
        if line.endswith("?") or (small and not _from_chat(line, said_here)):
            continue
        if _copied(line, [t for _at, _p, _u, t in RECENT]) or any(f"{u}:" in line.lower() for u in users):
            continue  # a chat line copied down isn't something to remember
        note = remember(line, about)
        if note:
            kept.append(note)
    log.info("chat ai: learned %d notes", len(kept))  # no words
    return kept
