"""Text to Speech: SprigCast reads chat, channel point redemptions and alert messages out loud, in a voice you pick.

Add Text to Speech (+ → Plugins → Text to Speech) to the blooms where it should talk (or to a sprig they share).
Its sound gets a strip in Sound like your mic, with its own fader, mute and ducking. On screen it shows nothing
unless you switch on Show a Card While Reading (user 2026-12-11): then, while a line is said, a glass card shows who
sent it and their whole message (wrapped, never cut), in the Style tab's Look like the other plugin cards.

    Voice          Free: your computer's own voices (Windows, Mac and Linux all have some) or Piper (free,
                   offline, if you have it). Your Own Key: ElevenLabs, Amazon Polly, Azure, Google Cloud, IBM
                   Watson, Gemini, Acapela, CereProc and TTS Monster, with a key from your own account (kept
                   encrypted on this computer, never in your garden file). Speed, Test Voice
    Backup Voice   when a voice with a key fails (no key, out of credit, no internet), a free voice says it
    What Gets Read chat (everyone, subs, VIPs or mods; every message or only !tts), one channel point reward's
                   text, and the message viewers leave with a cheer or resub; Say Who ("Fern says")
    Filters        links skipped, longest message, a wait per viewer, words that are never read

One message at a time: the next waits until this one is said (at most 20 waiting; the oldest go). Each voice is
made on a helper, never on the render or mixer thread; nothing runs while it's off air, and nothing is read that
came before it went on air.

Apps: {"do": "tts.say", "text": "hello"} says something; tts.skip stops the one speaking; tts.clear drops all
waiting; tts.pause / tts.resume hold the queue. Hotkeys (Settings → Hotkeys): Skip, Pause or Resume, Clear Waiting.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import hmac
import io
import json
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import weakref
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from sprigcast import community
from sprigcast.chat.feed import CHAT_READERS, FEED
from sprigcast.control.native import ApiError, register_action
from sprigcast.core import cards, moments, painted, showing
from sprigcast.core.source import Source, register
from sprigcast.events import EVENT_READERS, EVENTS, StreamEvent
from sprigcast.plugin_hooks import register_hotkeys

log = logging.getLogger(__name__)

PLUGIN = {"id": "text_to_speech", "name": "Text to Speech", "version": 75, "adds": "Source",
          "works_with": "Chat, channel point rewards and alerts; free voices or your own ElevenLabs, Polly, Azure, "
                        "Google, Watson, Gemini, Acapela, CereProc or TTS Monster key",
          "needs": ("Your Own Key voices: a key from your own account", "Piper voices: Piper and a voice file (both free)",),
          "about": "Reads chat, channel point rewards and alert messages out loud, in a free voice or your own.",
          "new": "A Kick reward can be read out loud too: pick it beside the Twitch one. Before: On Build its card shows only while you right-click it and pick Show Sample, so it never covers the canvas. Before: Simpler settings: one Quick Start with what you set first, the rest under More."}

KIND = "text_to_speech"
CHAT_READERS.add(KIND)  # a bloom with Text to Speech keeps chat read
EVENT_READERS.add(KIND)  # and your Twitch events

RATE = 48000
MOST_WAITING = 20
MOST_SECONDS = 60.0  # one message is never longer than this
TIMEOUT_S = 20.0
AGENT = "SprigCast"

# Engines: key -> (name, group). Free first, then the ones that need your own key (A to Z), the way the form lists
# them (user 2026-12-05: "organize the voices ... neat and on brand").
ENGINES = {
    "system": ("Computer Voices", "Free"),
    "piper": ("Piper (Offline)", "Free"),
    "acapela": ("Acapela Cloud", "Your Own Key"),
    "polly": ("Amazon Polly", "Your Own Key"),
    "azure": ("Azure Speech", "Your Own Key"),
    "cereproc": ("CereProc Cloud", "Your Own Key"),
    "elevenlabs": ("ElevenLabs", "Your Own Key"),
    "gemini": ("Gemini", "Your Own Key"),
    "google": ("Google Cloud", "Your Own Key"),
    "watson": ("IBM Watson", "Your Own Key"),
    "ttsmonster": ("TTS Monster", "Your Own Key"),
}
FREE = ("system", "piper")

# Where each key is kept (encrypted for this user: settings_dialog.save_secret), and which engine shows it.
SECRETS = {
    "elevenlabs_key": "text_to_speech/elevenlabs",
    "polly_key_id": "text_to_speech/polly_id",
    "polly_secret": "text_to_speech/polly_secret",
    "azure_key": "text_to_speech/azure",
    "google_key": "text_to_speech/google",
    "watson_key": "text_to_speech/watson",
    "gemini_key": "text_to_speech/gemini",
    "acapela_email": "text_to_speech/acapela_email",
    "acapela_password": "text_to_speech/acapela_password",
    "cereproc_account": "text_to_speech/cereproc_account",
    "cereproc_password": "text_to_speech/cereproc_password",
    "ttsmonster_key": "text_to_speech/ttsmonster",
}
SECRET_ENGINE = {key: key.split("_")[0] for key in SECRETS}

# Voices offered for the services (each also takes a voice id typed in: your own cloned voices).
CLOUD_VOICES = {
    "elevenlabs": [("21m00Tcm4TlvDq8ikWAM", "Rachel"), ("EXAVITQu4vr4xnSDxMaL", "Sarah"),
                   ("ErXwobaYiN019PkySvjV", "Antoni"), ("TxGEqnHWrfWFTfGW9XjX", "Josh"),
                   ("pNInz6obpgDQGcFmaJgB", "Adam"), ("XB0fDUnXU5powFXDhCwa", "Charlotte")],
    "polly": [("Joanna", "Joanna"), ("Matthew", "Matthew"), ("Ruth", "Ruth"), ("Stephen", "Stephen"),
              ("Amy", "Amy (British)"), ("Brian", "Brian (British)"), ("Olivia", "Olivia (Australian)")],
    "azure": [("en-US-JennyNeural", "Jenny"), ("en-US-GuyNeural", "Guy"), ("en-US-AriaNeural", "Aria"),
              ("en-US-DavisNeural", "Davis"), ("en-GB-SoniaNeural", "Sonia (British)"),
              ("en-AU-NatashaNeural", "Natasha (Australian)")],
    "google": [("en-US-Neural2-F", "Neural2 F"), ("en-US-Neural2-J", "Neural2 J"),
               ("en-US-Standard-C", "Standard C"), ("en-GB-Neural2-A", "Neural2 A (British)")],
    "watson": [("en-US_AllisonV3Voice", "Allison"), ("en-US_MichaelV3Voice", "Michael"),
               ("en-US_LisaV3Voice", "Lisa"), ("en-GB_KateV3Voice", "Kate (British)")],
    "gemini": [(name, f"{name} ({kind})") for name, kind in (
        ("Kore", "Firm"), ("Puck", "Upbeat"), ("Zephyr", "Bright"), ("Charon", "Informative"),
        ("Fenrir", "Excitable"), ("Leda", "Youthful"), ("Aoede", "Breezy"), ("Sulafat", "Warm"),
        ("Achird", "Friendly"), ("Sadachbia", "Lively"))],
    "acapela": [("Ryan22k_NT", "Ryan"), ("Sharon22k_NT", "Sharon"), ("Laura22k_NT", "Laura"),
                ("Rachel22k_NT", "Rachel (British)")],
    "cereproc": [("Heather", "Heather"), ("Isabella", "Isabella"), ("William", "William"), ("Adam", "Adam")],
    "ttsmonster": [],  # your account's voices: type a voice id (TTS Monster's site lists them)
}

FILTERS_DEFAULT = ""
LINK = re.compile(r"(?i)\b(?:https?://|www\.)\S+|\b\S+\.(?:com|net|org|tv|gg|io|ly|co|me)(?:/\S*)?\b")
REPEATS = re.compile(r"(.)\1{4,}")  # "noooooooo" is said "nooo"
SPACES = re.compile(r"\s+")


# Words --------------------------------------------------------------------------------------------------------

def clean(text: str, settings: dict[str, Any], blocked: list[str] | None = None) -> str:
    """What gets said: links out (when Skip Links is on), long runs of one letter cut, at most Longest Message
    letters; "" when a blocked word is in it (or nothing is left)."""
    text = str(text or "")
    if settings.get("skip_links", True):
        text = LINK.sub(" ", text)
    text = REPEATS.sub(lambda m: m.group(1) * 3, text)
    text = SPACES.sub(" ", text).strip()
    words = blocked if blocked is not None else blocked_words(settings)
    lowered = f" {text.lower()} "
    if any(f" {w} " in lowered or (len(w) > 3 and w in lowered) for w in words):
        return ""
    most = int(_n(settings, "max_letters", 200, 10, 1000))
    if len(text) > most:
        text = text[:most].rsplit(" ", 1)[0] if " " in text[:most] else text[:most]
    return text if any(c.isalnum() for c in text) else ""


def blocked_words(settings: dict[str, Any]) -> list[str]:
    return [w.strip().lower() for w in re.split(r"[,\n]", str(settings.get("blocked_words") or "")) if w.strip()]


def _n(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError):
        return default
    return min(high, max(low, value)) if value == value else default


def allowed(badges: tuple[str, ...], who: str) -> bool:
    """Whether a chatter with these badges may be read: "everyone", "subs", "vips" or "mods" (and those above)."""
    badges = set(badges or ())
    if "broadcaster" in badges or who == "everyone":
        return True
    ranks = {"mods": {"moderator"}, "vips": {"moderator", "vip"},
             "subs": {"moderator", "vip", "subscriber", "founder"}}
    return bool(badges & ranks.get(who, set()))


def from_chat(text: str, settings: dict[str, Any]) -> str | None:
    """The part of a chat line to read, or None when this line isn't read (a command, or not !tts in !tts mode)."""
    text = str(text or "").strip()
    command = str(settings.get("chat_command") or "!tts").strip().lower()
    if settings.get("chat_mode", "command") == "command":
        first, _, rest = text.partition(" ")
        return rest.strip() if first.lower() == command and rest.strip() else None
    return None if text.startswith("!") else text


def said_with_name(name: str, text: str, settings: dict[str, Any]) -> str:
    if settings.get("say_name", True) and name:
        return f"{name} says: {text}"
    return text


REWARD_TITLE = "Read My Message"


def reward_title(settings: dict[str, Any]) -> str:
    return str(settings.get("reward") or "").strip() or REWARD_TITLE


def _own_reward():
    from sprigcast import community

    return community.OwnReward(REWARD_TITLE, 300, "Type what you want read out loud", key="text_to_speech",
                               ask_text=True)


def _own_kick_reward():
    from sprigcast import community

    return community.KickReward(REWARD_TITLE, 300, "Type what you want read out loud", key="text_to_speech:kick",
                                ask_text=True)


class _Later:  # the reward, made on first use (importing community here would pull Qt into tests that don't need it)
    def __init__(self, make):
        self.__dict__.update(_make=make, _made=None)

    def __getattr__(self, name: str):
        if self._made is None:
            self.__dict__["_made"] = self._make()
        return getattr(self._made, name)


REWARD, KICK_REWARD = _Later(_own_reward), _Later(_own_kick_reward)


def _reward_of(event: StreamEvent):
    """Your picked reward this event redeems, on its own platform, or None."""
    reward = KICK_REWARD if event.platform == "kick" else REWARD
    return reward if event.kind == "redeem" and event.reward_id and event.reward_id == reward.id else None


def from_event(event: StreamEvent, settings: dict[str, Any]) -> str | None:
    """What to read for one of your Twitch events, or None."""
    if event.kind == "redeem":
        if not settings.get("reward_on", True):
            return None
        ours = _reward_of(event) is not None and settings.get("make_reward", True)
        wanted = reward_title(settings).lower() if settings.get("make_reward", True) else \
            str(settings.get("reward") or "").strip().lower()
        if not ours and (not wanted or event.reward.strip().lower() != wanted):
            return None
        return event.text or None
    if event.kind in ("cheer", "resub", "sub") and settings.get("alerts_on", True):
        if event.kind == "cheer" and event.amount < _n(settings, "min_bits", 100, 1, 1_000_000):
            return None
        return event.text or None
    return None


# Sound in -----------------------------------------------------------------------------------------------------

def decode(data: bytes) -> np.ndarray:
    """A sound file's bytes (wav, mp3, ogg...) as float32 stereo at 48 kHz, at most MOST_SECONDS."""
    import av

    from sprigcast.sources.media import sound_resampler

    most = int(MOST_SECONDS * RATE)
    pieces, got = [], 0
    with av.open(io.BytesIO(data)) as box:
        stream = next(s for s in box.streams if s.type == "audio")
        resampler = sound_resampler(RATE)
        for frame in box.decode(stream):
            for out in resampler.resample(frame):
                block = out.to_ndarray().reshape(-1, 2)
                pieces.append(block)
                got += len(block)
            if got >= most:
                break
    if not pieces:
        raise ValueError("no sound in it")
    return np.ascontiguousarray(np.concatenate(pieces)[:most], dtype=np.float32)


def pcm16(data: bytes, rate: int) -> np.ndarray:
    """Raw 16-bit mono PCM (what Polly, ElevenLabs and Gemini give) as float32 stereo at 48 kHz."""
    mono = np.frombuffer(data[: len(data) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0
    if rate != RATE and len(mono):
        try:
            import soxr

            mono = soxr.resample(mono, rate, RATE).astype(np.float32)
        except ImportError:  # never on a built SprigCast: a plain stretch
            mono = np.interp(np.linspace(0, len(mono) - 1, int(len(mono) * RATE / rate)),
                             np.arange(len(mono)), mono).astype(np.float32)
    mono = mono[: int(MOST_SECONDS * RATE)]
    return np.ascontiguousarray(np.stack([mono, mono], axis=1))


# Free voices --------------------------------------------------------------------------------------------------

def _run(args: list[str], text: str = "", timeout: float = TIMEOUT_S) -> bytes:
    """A helper program's output; text goes in on its input (never on the command line: no quoting, nothing in a
    process list). No window flashes up on Windows."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    done = subprocess.run(args, input=text.encode("utf-8"), capture_output=True, timeout=timeout,
                          creationflags=flags, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"{Path(args[0]).name} answered {done.returncode}")
    return done.stdout


_SYSTEM_VOICES: list[tuple[str, str]] | None = None
_VOICES_LOCK = threading.Lock()


def system_voices() -> list[tuple[str, str]]:
    """This computer's own voices: (id, name), A to Z. Read once a run (opening the form again doesn't wait)."""
    global _SYSTEM_VOICES
    with _VOICES_LOCK:
        if _SYSTEM_VOICES is None:
            try:
                _SYSTEM_VOICES = sorted(_read_system_voices(), key=lambda v: v[1].lower())
            except Exception as exc:  # noqa: BLE001 (none to list: the default voice still speaks)
                log.info("text to speech: computer voices not listed (%s)", type(exc).__name__)
                _SYSTEM_VOICES = []
    from sprigcast.core.lang import tr

    return [("", tr("Default Voice"))] + _SYSTEM_VOICES


def voices_listed() -> list[tuple[str, str]]:
    """The voices for a settings form, never waiting: the Default Voice only while they're still being read (they
    are read on a helper thread from start-up, warm_voices). Dew's app sweep (0.6 test build 2): the settings
    opened 0.55 s late on Windows, the form reading the classic voices through PowerShell itself."""
    if _SYSTEM_VOICES is None:
        warm_voices()
        from sprigcast.core.lang import tr

        return [("", tr("Default Voice"))]
    return system_voices()


def warm_voices() -> None:
    """Read the voices on a helper thread as a leaf is made, so its settings open at once (Dew, 0.6 test build 2:
    1.2 s on Windows, the classic voices are listed by a PowerShell)."""
    global _WARMING
    if _SYSTEM_VOICES is None and not _WARMING:
        _WARMING = True
        threading.Thread(target=system_voices, name="tts voices", daemon=True).start()


_WARMING = False
# Read once SprigCast has settled after opening (a TTS leaf in a bloom off air isn't made until it's shown, so its
# settings would otherwise be the first to ask): ready long before anyone opens the form.
_warm_later = threading.Timer(20.0, warm_voices)
_warm_later.daemon = True
_warm_later.start()


def _read_system_voices() -> list[tuple[str, str]]:
    if sys.platform == "win32":
        out = []
        try:
            from winrt.windows.media.speechsynthesis import SpeechSynthesizer

            for voice in SpeechSynthesizer.all_voices:
                out.append((f"onecore:{voice.id}", f"{voice.display_name} ({voice.language})"))
        except Exception as exc:  # noqa: BLE001 (an older Windows: the classic voices below)
            log.info("text to speech: Windows voices not read (%s)", type(exc).__name__)
        names = {name.split(" (")[0] for _, name in out}
        for name in _sapi_voices():
            if name not in names:
                out.append((f"sapi:{name}", f"{name} (Classic)"))
        return out
    if sys.platform == "darwin":
        lines = _run(["say", "-v", "?"]).decode("utf-8", "replace").splitlines()
        out = []
        for line in lines:
            match = re.match(r"^(.+?)\s{2,}([a-z]{2}[_-][A-Z]{2})\b", line)
            if match:
                out.append((match.group(1).strip(), f"{match.group(1).strip()} ({match.group(2)})"))
        return out
    espeak = shutil.which("espeak-ng") or shutil.which("espeak")
    if not espeak:
        return []
    out = []
    for line in _run([espeak, "--voices"]).decode("utf-8", "replace").splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 4:
            out.append((parts[4] if len(parts) > 4 else parts[1], f"{parts[3]} ({parts[1]})"))
    return out


SAPI_LIST = ("Add-Type -AssemblyName System.Speech; (New-Object System.Speech.Synthesis.SpeechSynthesizer)"
             ".GetInstalledVoices() | Where-Object Enabled | ForEach-Object { $_.VoiceInfo.Name }")
SAPI_SAY = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$v = $env:SPRIGCAST_TTS_VOICE; if ($v) { $s.SelectVoice($v) }; $s.Rate = [int]$env:SPRIGCAST_TTS_RATE; "
            "$s.SetOutputToWaveFile($env:SPRIGCAST_TTS_OUT); $s.Speak([Console]::In.ReadToEnd()); $s.Dispose()")


def _sapi_voices() -> list[str]:
    try:
        text = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SAPI_LIST], timeout=15)
    except Exception:  # noqa: BLE001
        return []
    return [line.strip() for line in text.decode("utf-8", "replace").splitlines() if line.strip()]


def speak_system(text: str, voice: str, speed: float) -> np.ndarray:
    """One of this computer's own voices. speed: 0.5 to 2 (1 is the voice's own pace)."""
    if sys.platform == "win32":
        if not voice.startswith("sapi:"):
            try:
                return _speak_onecore(text, voice[len("onecore:"):] if voice else "", speed)
            except ImportError:
                voice = ""  # no Windows Runtime parts: the classic voices
        return _speak_sapi(text, voice[len("sapi:"):], speed)
    with tempfile.TemporaryDirectory(prefix="sprigcast-tts-") as folder:
        out = Path(folder) / "said.wav"
        if sys.platform == "darwin":
            args = ["say", "-o", str(out), "--data-format=LEI16@24000", "-r", str(int(175 * speed)), "-f", "-"]
            if voice:
                args[1:1] = ["-v", voice]
            _run(args, text)
        else:
            espeak = shutil.which("espeak-ng") or shutil.which("espeak")
            if not espeak:
                raise RuntimeError("no espeak-ng: install it (sudo apt install espeak-ng) for computer voices")
            args = [espeak, "-w", str(out), "-s", str(int(175 * speed)), "--stdin"]
            if voice:
                args[1:1] = ["-v", voice]
            _run(args, text)
        return decode(out.read_bytes())


def _speak_onecore(text: str, voice_id: str, speed: float) -> np.ndarray:
    """Windows 10 and 11's voices (the ones in Settings → Time and language → Speech), through the Windows
    Runtime: no helper program, about 100 ms for a line."""
    import asyncio

    from winrt.runtime import ApartmentType, init_apartment
    from winrt.windows.media.speechsynthesis import SpeechSynthesizer
    from winrt.windows.storage.streams import DataReader

    async def make() -> bytes:
        synth = SpeechSynthesizer()
        if voice_id:
            for voice in SpeechSynthesizer.all_voices:
                if voice.id == voice_id:
                    synth.voice = voice
                    break
        try:
            synth.options.speaking_rate = max(0.5, min(6.0, speed))
        except Exception:  # noqa: BLE001 (Windows 10 before 1709 has no rate)
            pass
        stream = await synth.synthesize_text_to_stream_async(text)
        size = int(stream.size)
        reader = DataReader(stream.get_input_stream_at(0))
        await reader.load_async(size)
        data = bytearray(size)
        reader.read_bytes(data)
        return bytes(data)

    try:
        init_apartment(ApartmentType.MULTI_THREADED)  # this helper thread talks to Windows' speech service
    except Exception:  # noqa: BLE001 (already set up on this thread)
        pass
    return decode(asyncio.run(make()))


def _speak_sapi(text: str, voice: str, speed: float) -> np.ndarray:
    import os

    with tempfile.TemporaryDirectory(prefix="sprigcast-tts-") as folder:
        out = Path(folder) / "said.wav"
        rate = int(max(-10, min(10, round((speed - 1) * 10))))
        env = {**os.environ, "SPRIGCAST_TTS_VOICE": voice, "SPRIGCAST_TTS_RATE": str(rate),
               "SPRIGCAST_TTS_OUT": str(out)}
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", SAPI_SAY],
                              input=text.encode("utf-8"), capture_output=True, timeout=TIMEOUT_S, env=env,
                              creationflags=flags, check=False)
        if done.returncode != 0 or not out.exists():
            raise RuntimeError("the Windows voice didn't speak")
        return decode(out.read_bytes())


def speak_piper(text: str, settings: dict[str, Any], speed: float) -> np.ndarray:
    """Piper (github.com/rhasspy/piper), free and offline: its program and a voice file you downloaded."""
    program = str(settings.get("piper_program") or "").strip() or shutil.which("piper") or ""
    model = str(settings.get("piper_voice_file") or "").strip()
    if not program or not model:
        raise RuntimeError("pick Piper's program and a voice file (.onnx) first")
    with tempfile.TemporaryDirectory(prefix="sprigcast-tts-") as folder:
        out = Path(folder) / "said.wav"
        _run([program, "--model", model, "--output_file", str(out), "--length_scale", f"{1 / max(0.5, speed):.2f}"],
             text, timeout=TIMEOUT_S * 2)
        return decode(out.read_bytes())


# Voices with your own key ---------------------------------------------------------------------------------------

class NeedsKey(RuntimeError):
    """This voice needs its key (or its password) first."""


def _web(url: str, body: bytes | None = None, headers: dict[str, str] | None = None, method: str | None = None,
         timeout: float = TIMEOUT_S) -> bytes:
    request = urllib.request.Request(url, data=body, method=method or ("POST" if body is not None else "GET"),
                                     headers={"User-Agent": AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310 (fixed https addresses)
            return answer.read()
    except urllib.error.HTTPError as exc:
        reason = {401: "the key was refused", 402: "out of credit", 403: "the key was refused",
                  429: "too many at once or out of credit"}.get(exc.code, f"the service answered {exc.code}")
        raise RuntimeError(reason) from None


def _json(url: str, data: dict, headers: dict[str, str] | None = None) -> dict:
    answer = _web(url, json.dumps(data).encode("utf-8"), {"Content-Type": "application/json", **(headers or {})})
    return json.loads(answer.decode("utf-8") or "{}")


def _need(secrets: dict[str, str], *keys: str) -> list[str]:
    values = [str(secrets.get(k) or "").strip() for k in keys]
    if not all(values):
        raise NeedsKey("add your key first")
    return values


def speak_cloud(engine: str, text: str, voice: str, settings: dict[str, Any], secrets: dict[str, str],
                speed: float) -> np.ndarray:
    if engine == "elevenlabs":
        (key,) = _need(secrets, "elevenlabs_key")
        voice = voice or CLOUD_VOICES["elevenlabs"][0][0]
        url = (f"https://api.elevenlabs.io/v1/text-to-speech/{urllib.parse.quote(voice)}"
               "?output_format=pcm_24000")
        body = {"text": text, "model_id": str(settings.get("elevenlabs_model") or "eleven_flash_v2_5"),
                "voice_settings": {"speed": max(0.7, min(1.2, speed))}}
        return pcm16(_web(url, json.dumps(body).encode(), {"xi-api-key": key, "Content-Type": "application/json"}),
                     24000)
    if engine == "polly":
        key_id, secret = _need(secrets, "polly_key_id", "polly_secret")
        region = str(settings.get("polly_region") or "us-east-1").strip()
        body = json.dumps({"OutputFormat": "pcm", "SampleRate": "16000", "Text": _ssml_rate(text, speed),
                           "TextType": "ssml", "VoiceId": voice or "Joanna",
                           "Engine": str(settings.get("polly_engine") or "neural")}).encode()
        url = f"https://polly.{region}.amazonaws.com/v1/speech"
        return pcm16(_web(url, body, _aws_headers(url, body, region, key_id, secret)), 16000)
    if engine == "azure":
        (key,) = _need(secrets, "azure_key")
        region = str(settings.get("azure_region") or "eastus").strip()
        voice = voice or "en-US-JennyNeural"
        ssml = (f"<speak version='1.0' xml:lang='en-US'><voice name='{_xml(voice)}'>"
                f"<prosody rate='{int(round((speed - 1) * 100)):+d}%'>{_xml(text)}</prosody></voice></speak>")
        return decode(_web(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", ssml.encode("utf-8"),
                           {"Ocp-Apim-Subscription-Key": key, "Content-Type": "application/ssml+xml",
                            "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm"}))
    if engine == "google":
        (key,) = _need(secrets, "google_key")
        voice = voice or "en-US-Neural2-F"
        answer = _json(f"https://texttospeech.googleapis.com/v1/text:synthesize?key={urllib.parse.quote(key)}",
                       {"input": {"text": text}, "voice": {"languageCode": "-".join(voice.split("-")[:2]),
                                                           "name": voice},
                        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000,
                                        "speakingRate": max(0.25, min(4.0, speed))}})
        return decode(base64.b64decode(answer.get("audioContent") or ""))
    if engine == "watson":
        (key,) = _need(secrets, "watson_key")
        base = str(settings.get("watson_url") or "").strip().rstrip("/")
        if not base.startswith("https://"):
            raise NeedsKey("add your service's URL (from IBM Cloud) first")
        auth = base64.b64encode(f"apikey:{key}".encode()).decode()
        url = f"{base}/v1/synthesize?voice={urllib.parse.quote(voice or 'en-US_AllisonV3Voice')}"
        return decode(_web(url, json.dumps({"text": text}).encode(),
                           {"Authorization": f"Basic {auth}", "Content-Type": "application/json",
                            "Accept": "audio/wav;rate=24000"}))
    if engine == "gemini":
        (key,) = _need(secrets, "gemini_key")
        model = str(settings.get("gemini_model") or "gemini-3.8-flash-tts").strip()
        answer = _json("https://generativelanguage.googleapis.com/v1beta/interactions",
                       {"model": model, "input": [{"type": "user_input", "content": [{"type": "text", "text": text}]}],
                        "response_format": {"type": "audio", "mime_type": "audio/wav"},
                        "generation_config": {"speech_config": [{"voice": voice or "Kore"}]}},
                       {"x-goog-api-key": key})
        data = ""
        for step in answer.get("steps") or []:
            if step.get("type") == "model_output":
                for part in step.get("content") or []:
                    if part.get("type") == "audio" and part.get("data"):
                        data = part["data"]
        if not data:
            raise RuntimeError("Gemini sent no sound")
        return decode(base64.b64decode(data))
    if engine == "acapela":
        email, password = _need(secrets, "acapela_email", "acapela_password")
        token = _acapela_token(email, password)
        query = urllib.parse.urlencode({"voice": voice or "Ryan22k_NT", "text": text, "output": "stream",
                                        "type": "wav", "speed": int(max(50, min(200, speed * 100)))})
        return decode(_web(f"https://www.acapela-cloud.com/api/command/?{query}",
                           headers={"Authorization": f"Token {token}"}))
    if engine == "cereproc":
        account, password = _need(secrets, "cereproc_account", "cereproc_password")
        body = (f"<?xml version='1.0'?><speakSimple><accountID>{_xml(account)}</accountID>"
                f"<password>{_xml(password)}</password><voice>{_xml(voice or 'Heather')}</voice>"
                f"<text>{_xml(text)}</text><audioFormat>wav</audioFormat></speakSimple>").encode("utf-8")
        answer = _web("https://cerevoice.com/rest/rest_1_1.php", body, {"Content-Type": "text/xml"}).decode()
        match = re.search(r"<fileUrl>(.*?)</fileUrl>", answer)
        if not match:
            raise RuntimeError("CereProc sent no sound")
        return decode(_web(match.group(1).replace("&amp;", "&")))
    if engine == "ttsmonster":
        (key,) = _need(secrets, "ttsmonster_key")
        if not voice:
            raise NeedsKey("type a TTS Monster voice id first")
        answer = _json("https://api.console.tts.monster/generate", {"voice_id": voice, "message": text[:500]},
                       {"Authorization": key})
        url = str(answer.get("url") or "")
        if not url.startswith("https://"):
            raise RuntimeError("TTS Monster sent no sound")
        return decode(_web(url))
    raise RuntimeError("that voice service isn't known")


_ACAPELA: dict[str, str] = {}


def _acapela_token(email: str, password: str) -> str:
    if email not in _ACAPELA:
        answer = _json("https://www.acapela-cloud.com/api/login/", {"email": email, "password": password})
        token = str(answer.get("token") or "")
        if not token:
            raise NeedsKey("Acapela didn't accept that email and password")
        _ACAPELA[email] = token
    return _ACAPELA[email]


def _xml(text: str) -> str:
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace("'", "&apos;").replace('"', "&quot;"))


def _ssml_rate(text: str, speed: float) -> str:
    return f"<speak><prosody rate='{int(round(speed * 100))}%'>{_xml(text)}</prosody></speak>"


def _aws_headers(url: str, body: bytes, region: str, key_id: str, secret: str,
                 now: _dt.datetime | None = None) -> dict[str, str]:
    """Amazon's request signature (Signature Version 4) for a Polly call."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    host = urllib.parse.urlsplit(url).netloc
    path = urllib.parse.urlsplit(url).path or "/"
    payload = hashlib.sha256(body).hexdigest()
    signed = "content-type;host;x-amz-date"
    canonical = "\n".join(["POST", path, "", "content-type:application/json", f"host:{host}",
                           f"x-amz-date:{stamp}", "", signed, payload])
    scope = f"{day}/{region}/polly/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()])

    def mac(key: bytes, text: str) -> bytes:
        return hmac.new(key, text.encode(), hashlib.sha256).digest()

    key = mac(mac(mac(mac(f"AWS4{secret}".encode(), day), region), "polly"), "aws4_request")
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    return {"Content-Type": "application/json", "X-Amz-Date": stamp,
            "Authorization": f"AWS4-HMAC-SHA256 Credential={key_id}/{scope}, SignedHeaders={signed}, "
                             f"Signature={signature}"}


# Choosing and saying ---------------------------------------------------------------------------------------------

def read_secrets() -> dict[str, str]:
    from sprigcast.app.settings_dialog import read_secret

    return {key: read_secret(name) for key, name in SECRETS.items()}


def voices_for(engine: str) -> list[tuple[str, str]]:
    if engine == "system":
        return voices_listed()
    if engine == "piper":
        return [("", "The Voice File Below")]
    return list(CLOUD_VOICES.get(engine, []))


def speak(text: str, settings: dict[str, Any], secrets: dict[str, str] | None = None) -> tuple[np.ndarray, str]:
    """(the samples, which voice said it). A voice with a key that fails falls back to the Backup Voice."""
    engine = str(settings.get("engine") or "system")
    voice = str(settings.get("voice") or "")
    speed = _n(settings, "speed", 100, 50, 200) / 100
    if engine in FREE:
        return (speak_piper(text, settings, speed) if engine == "piper" else speak_system(text, voice, speed)), engine
    try:
        return speak_cloud(engine, text, voice, settings, secrets if secrets is not None else read_secrets(),
                           speed), engine
    except Exception as exc:  # noqa: BLE001 (no key, no internet, out of credit: a free voice says it instead)
        if not settings.get("backup_on", True):
            raise
        log.info("text to speech: %s didn't speak (%s); the backup voice did", ENGINES[engine][0], exc)
        return speak_system(text, str(settings.get("backup_voice") or ""), speed), f"backup ({exc})"


@dataclass
class Line:
    text: str
    who: str = ""  # "twitch:123": the viewer, for their wait
    name: str = ""  # who sent it, for the card (Show a Card While Reading)
    samples: np.ndarray | None = None
    failed: bool = False


_SOURCES: weakref.WeakSet = weakref.WeakSet()  # Text to Speech leaves on air
_PAUSED = [False]
_SEEN: list = [-1, None]  # chat: the feed version last looked at, the newest line read (None: not looked yet)
_LAST: dict[str, float] = {}  # viewer -> time.monotonic() they were last read (Wait per Viewer)


# The card (Show a Card While Reading) ------------------------------------------------------------------------------

BOX = (780, cards.H)  # the glass card with the viewer's picture, like Fan Crown and the alerts
EYEBROW = "Text to Speech"
_SAMPLE_LINE = ("Fern", "Hello chat, the sloths say hi!")


def voice_name(settings: dict[str, Any]) -> str:
    """The voice as the form lists it ("Microsoft Aria"), never its id (a OneCore registry path)."""
    engine = str(settings.get("engine") or "system")
    group = ENGINES.get(engine, ("Computer Voices", ""))[0]
    voice = str(settings.get("voice") or "").strip()
    if not voice:
        return group
    named = dict(voices_listed() if engine == "system" else CLOUD_VOICES.get(engine, []))
    name = named.get(voice) or re.split(r"[\\/:]", voice.rstrip("\\/"))[-1].replace("_", " ")
    return f"{group}  ·  {name}" if name else group


def card_text(line: "Line") -> str:
    """The message on the card: what was said, without the "Fern says:" the voice adds (the card names them)."""
    if line.name and line.text.startswith(f"{line.name} says: "):
        return line.text[len(line.name) + 7:]
    return line.text


def paint_card(name: str, text: str, foot: str, settings: dict[str, Any], detail: float = 1.0):
    """The glass card: the viewer's picture, their name, their whole message wrapped (user 2026-12-10, nothing on a
    card is cut) and, in the Preview, which voice reads it."""
    from sprigcast.core import people_card

    look = cards.look_of(settings)
    from sprigcast.core import medal_card

    medal = medal_card.wanted(look)  # (user 2026-12-24) the medallion card: what they said hangs under the bar
    line = foot if medal else (f"{text}  ·  {foot}" if foot else text)
    shown = cards.Words(cards.marked(name) if name else "Someone", eyebrow=EYEBROW)
    person = people_card.Person(name, people_card.face(name) if name else None)
    return people_card.paint_spotlight(BOX[0], shown, person, line, look, detail, height=BOX[1],
                                       quote=text if medal else "")


@register(KIND)
class TextToSpeechSource(Source):
    label = "Text to Speech"
    defaults = {
        "engine": "system", "voice": "", "speed": 100,
        "piper_program": "", "piper_voice_file": "",
        "polly_region": "us-east-1", "azure_region": "eastus", "watson_url": "",
        "backup_on": True, "backup_voice": "",
        "chat_on": True, "chat_who": "everyone", "chat_mode": "command", "chat_command": "!tts", "say_name": True,
        "reward_on": True, "make_reward": True, "reward": "", "reward_cost": 300, "alerts_on": True, "min_bits": 100,
        "skip_links": True, "max_letters": 200, "viewer_wait": 30, "blocked_words": FILTERS_DEFAULT,
        **community.WAIT_DEFAULTS,
        # (user 2026-12-11 "tts does not have looks ... the option to not show overlay") off: nothing on screen
        "show_card": False,
        "text_color": "#f2f7f3", "card_color": "#151c19e0", "accent_color": "#4fd88f", "font": "", "text_scale": 100,
        "corners": "leaf", "custom_look": "",
    }
    ranges = {"speed": (50, 200, 5, " %"), "max_letters": (20, 500, 10, " letters"), "viewer_wait": (0, 600, 5, " s"),
              "min_bits": (1, 10000, 1, ""), "reward_cost": (1, 1_000_000, 50, ""), **community.WAIT_RANGES}
    secrets = dict(SECRETS)
    choices = {
        community.QUEUE_KEY: community.queue_choices,
        "engine": tuple((key, f"{name}  ·  {group}") for key, (name, group) in ENGINES.items()),
        "backup_voice": voices_listed,
        "chat_who": (("everyone", "Everyone"), ("subs", "Subs, VIPs and Mods"), ("vips", "VIPs and Mods"),
                     ("mods", "Mods Only")),
        "chat_mode": (("command", "Only With the Command"), ("all", "Every Message")),
    }
    follows = {"voice": ("engine", voices_for)}
    shows_when = {
        "voice": ("engine", tuple(k for k in ENGINES if k != "piper")),
        "piper_program": ("engine", ("piper",)), "piper_voice_file": ("engine", ("piper",)),
        "polly_region": ("engine", ("polly",)), "azure_region": ("engine", ("azure",)),
        "watson_url": ("engine", ("watson",)),
        **{key: ("engine", (engine,)) for key, engine in SECRET_ENGINE.items()},
        "backup_on": ("engine", tuple(k for k in ENGINES if k not in FREE)),
        "backup_voice": ("engine", tuple(k for k in ENGINES if k not in FREE)),
        "chat_who": ("chat_on", (True,)), "chat_mode": ("chat_on", (True,)), "chat_command": ("chat_on", (True,)),
        "reward": ("make_reward", (False,)), "make_reward": ("reward_on", (True,)),
        "reward_id": ("make_reward", (True,)), "kick_reward_id": ("make_reward", (True,)), "min_bits": ("alerts_on", (True,)),
    }
    cards = (
        ("Voice", ("engine", "voice", "piper_program", "piper_voice_file", "speed")),
        ("Your Key", ("elevenlabs_key", "polly_key_id", "polly_secret", "polly_region", "azure_key", "azure_region",
                      "google_key", "watson_key", "watson_url", "gemini_key", "acapela_email", "acapela_password",
                      "cereproc_account", "cereproc_password", "ttsmonster_key", "backup_on", "backup_voice")),
        ("What Gets Read", ("chat_on", "chat_who", "chat_mode", "chat_command", "say_name", "reward_on", "make_reward",
                            "reward_id", "kick_reward_id", "reward", "alerts_on", "min_bits")),
        ("Filters", ("skip_links", "max_letters", "viewer_wait", "blocked_words")),
        ("Queue", community.WAIT_KEYS),
        ("On Screen", ("show_card",)),
    )
    # (user 2026-12-08) your own reward is picked from Tools > Rewards (its cost is set there); off: another app's
    # reward, by its title
    reward_picks = {"reward_id": ("twitch", lambda: REWARD), "kick_reward_id": ("kick", lambda: KICK_REWARD)}
    form_hides = ("reward_cost",)
    labels = {"show_card": "Show a Card While Reading", "make_reward": "Use One of My Rewards", "reward_id": "Twitch Reward",
              "kick_reward_id": "Kick Reward",
              "reward": "Reward Title", "chat_on": "Read", "chat_who": "Who Can", "chat_mode": "Which Messages",
              "chat_command": "Command", "say_name": "Say Their Name", "reward_on": "Read a Reward",
              "alerts_on": "Read Alert Messages", "min_bits": "Fewest Bits", "skip_links": "Skip Links",
              "max_letters": "Longest Message", "viewer_wait": "Wait per Viewer", "blocked_words": "Never Read",
              "backup_on": "Free Voice If the Key Fails", "backup_voice": "Free Voice", **community.WAIT_LABELS}
    placeholders = {"reward": "Read My Message", "blocked_words": "Words Never Read, With Commas",
                    "watson_url": "https://api.us-south.text-to-speech.watson.cloud.ibm.com/instances/…",
                    "voice": "Pick One, or Type a Voice ID"}
    # (user 2026-12-22 "with this style") the step page; the key boxes show only for the voice picked, the queue
    # waits under More
    # (user 2026-12-23 "Tabs for long pages only") a long page: its steps as tabs, these short names on the pill
    # (user 2026-12-27 "Looks good" on Petal's plugins12) Quick Start holds what you set first; the rest is under More
    joined = {"chat_on": ("Read", (("chat_on", "Chat"), ("reward_on", "A Reward")))}  # both can be on
    number_only = ("speed",)
    steps = (("Quick Start", ("chat_on", "engine", "voice", "speed")),
             ("Who and What", ("chat_who", "chat_mode", "chat_command", "say_name", "make_reward", "reward_id",
                               "kick_reward_id", "reward", "alerts_on", "min_bits")),
             ("Voice", ("piper_program", "piper_voice_file", "elevenlabs_key", "polly_key_id", "polly_secret",
                        "polly_region", "azure_key", "azure_region", "google_key", "watson_key", "watson_url",
                        "gemini_key", "acapela_email", "acapela_password", "cereproc_account", "cereproc_password",
                        "ttsmonster_key", "backup_on", "backup_voice")))
    hints = {"viewer_wait": "Time Before the Same Viewer Is Read Again", "min_bits": "Twitch Cheers Only"}
    listed_sound = True  # its own strip in Sound: fader, mute, ducking
    sleeps = True
    keeps_picture = True
    sharp = True
    channel_order = painted.Frame.channel_order

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """The card a line gets while it's said (the Preview, and its look in Build): who sent it, their message,
        and the voice by its name. Nothing is spoken here."""
        from sprigcast.community import SAMPLE_NAMES

        s = {**cls.defaults, **settings}
        command = str(s.get("chat_command") or "!tts").strip()
        how = f"From chat by {command}" if s.get("chat_mode", "command") == "command" else "From chat"
        return paint_card(SAMPLE_NAMES[0], "Hello chat, the sloths say hi!", f"{how}  ·  {voice_name(s)}", s, detail)

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        warm_voices()
        self._lock = threading.Lock()
        self._waiting: deque[Line] = deque()
        self._now: Line | None = None
        self._making = False
        self._sound: np.ndarray | None = None  # what's playing, read by the mixer thread
        self._sound_at = 0
        self._quiet: np.ndarray | None = None
        self.status = "waiting for something to read"
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self._show = showing.Showing(owner=self.id)
        self._hidden_key: tuple | None = None
        _SOURCES.add(self)

    @property
    def size(self) -> tuple[int, int]:
        return BOX if self.settings.get("show_card", False) else (0, 0)  # off: sound only

    def update(self, settings: dict[str, Any]) -> None:
        super().update(settings)
        self._hidden_key = None
        self._card.forget()

    def video_frame(self) -> np.ndarray | None:
        """While a line is said (and Show a Card While Reading is on), the card; else nothing on screen."""
        settings = self.settings
        if not settings.get("show_card", False):
            return None
        line = self._now if (self._sound is not None or self._making) else None
        self._show.step(line is not None)
        if line is None and self._show.hidden:
            self._show.gone()
            if self._hidden_key == BOX:
                return None
            self._hidden_key = BOX
            self._card.drop()
            self._frame.release()
            return painted.clear_frame(*BOX)
        self._hidden_key = None
        if line is not None:
            self._shown = (line.name, card_text(line))
        name, text = getattr(self, "_shown", None) or _SAMPLE_LINE  # Build, before anything was said: the sample
        key = (name, text, cards.look_of(settings).key, self.detail)
        frame = self._card.picture(key, paint_card, name, text, "", dict(settings), self.detail)
        return self._show.out(frame)

    def wake(self) -> None:
        _SOURCES.add(self)
        _SEEN[1] = None  # what chat said while it was off air isn't read now

    def sleep(self) -> None:
        _SOURCES.discard(self)
        with self._lock:
            self._waiting.clear()
        self._sound = None
        self._frame.release()

    def stop(self) -> None:
        self.sleep()

    # Lines in (UI thread) ----------------------------------------------------------------------------------------

    def offer(self, text: str, who: str = "", name: str = "") -> bool:
        if not text:
            return False
        with self._lock:
            self._waiting.append(Line(text, who, name=name))
            while len(self._waiting) > MOST_WAITING:
                self._waiting.popleft()
        self._next()
        return True

    def skip(self) -> None:
        self._sound = None
        community.stage_free(KIND)

    def clear(self) -> None:
        with self._lock:
            self._waiting.clear()
        self._sound = None

    def _next(self) -> None:
        """Start making the next line's voice, once nothing is being made or said (one at a time)."""
        with self._lock:
            if self._making or self._sound is not None or _PAUSED[0] or not self._waiting:
                return
            if community.stage_busy(KIND, self.settings):  # another redemption is on screen: after it
                return
            line = self._now = self._waiting.popleft()
            self._making = True
        from sprigcast.core import workers

        workers.run(self._make, line, dict(self.settings), name="text-to-speech")

    def _make(self, line: Line, settings: dict[str, Any]) -> None:
        try:
            samples, said_by = speak(line.text, settings)
            self.status = "speaking" if said_by in ENGINES else f"speaking with the backup voice ({said_by[8:-1]})"
            community.stage_hold(KIND, len(samples) / RATE + 0.5, settings=settings)  # others wait while it's said
            self._sound_at, self._sound = 0, samples
        except Exception as exc:  # noqa: BLE001 (no voice at all: said in the status, the next one goes on)
            self.status = f"couldn't speak: {exc}"
            log.info("text to speech: nothing said (%s)", type(exc).__name__)
        finally:
            with self._lock:
                self._making = False

    # Sound (mixer thread) -------------------------------------------------------------------------------------

    def read_block(self, count: int) -> np.ndarray:
        sound = self._sound
        if sound is None:
            if self._quiet is None or len(self._quiet) != count:
                self._quiet = np.zeros((count, 2), dtype=np.float32)
            return self._quiet
        at = self._sound_at
        block = sound[at:at + count]
        self._sound_at = at + count
        if len(block) < count:
            self._sound = None
            block = np.concatenate([block, np.zeros((count - len(block), 2), dtype=np.float32)])
        return block.copy()


# Chat and events (UI thread) -----------------------------------------------------------------------------------

def take(text: str, name: str, who: str, settings: dict[str, Any], now: float, blocked: list[str] | None = None
         ) -> str:
    """What one viewer's line becomes ("" when it isn't read: filtered, or they wait for Wait per Viewer)."""
    said = clean(text, settings, blocked)
    if not said:
        return ""
    wait = _n(settings, "viewer_wait", 30, 0, 600)
    if who and wait and now - _LAST.get(who, -1e9) < wait:
        return ""
    if who:
        _LAST[who] = now
    return said_with_name(name, said, settings)


def read_chat(now: float | None = None) -> None:
    sources = list(_SOURCES)
    version = FEED.version
    if not sources or version == _SEEN[0]:
        return
    now = time.monotonic() if now is None else now
    _SEEN[0], lines = FEED.snapshot()
    if _SEEN[1] is None:  # what chat said before it came on air isn't read
        _SEEN[1] = max((line.at for line in lines), default=0.0)
        return
    newest = _SEEN[1]
    for line in lines:
        if line.at <= _SEEN[1]:
            continue
        newest = max(newest, line.at)
        message = line.message
        # A reward's text comes as its event (Reward, below); an Ignore List account's lines aren't read.
        if message.notice or message.reward or getattr(message, "ignored", ""):
            continue
        for source in sources:
            settings = source.settings
            if not settings.get("chat_on", True) or not allowed(message.badges, str(settings.get("chat_who"))):
                continue
            text = from_chat(message.text, settings)
            if text is None:
                continue
            who = f"{message.platform}:{message.user_id or message.user.lower()}"
            source.offer(take(text, message.user, who, settings, now), who, message.user)
    _SEEN[1] = newest


def _heard(event: StreamEvent) -> None:
    if not event.test and community.ignored_event(event):  # an Ignore List account: not read, points back
        if (reward := _reward_of(event)) is not None:
            reward.settle(event.ref, False)
        return
    heard = taken = False
    for source in list(_SOURCES):
        text = from_event(event, source.settings)
        if text:
            heard = True
            taken = source.offer(take(text, event.user, "", source.settings, time.monotonic()), "",
                                 event.user) or taken
    if heard and (reward := _reward_of(event)) is not None:
        reward.settle(event.ref, taken)  # not read (a wait, a filter): the viewer's points go back


EVENTS.listen(_heard)


_REWARD_LOOK = [0.0]


def _keep_reward(now: float | None = None) -> None:
    """Its own Twitch reward (Make My Reward), made or found every few seconds while it's on air, like the other
    plugins' rewards (Dew 2026-12-07: it was the only one the streamer had to make by hand)."""
    now = time.monotonic() if now is None else now
    if now - _REWARD_LOOK[0] < 5.0:
        return
    _REWARD_LOOK[0] = now
    source = next((s for s in list(_SOURCES) if s.settings.get("reward_on", True)
                   and s.settings.get("make_reward", True)), None)
    # a reward known only by its name: every Kick redemption is looked at
    community.hear_kick_redeems(KIND, any(s.settings.get("reward_on", True) and not s.settings.get("make_reward", True)
                                          and str(s.settings.get("reward") or "").strip() for s in list(_SOURCES)))
    if source is not None:
        KICK_REWARD.ensure(reward_title(source.settings), picked=source.settings.get("kick_reward_id"))
        REWARD.ensure(reward_title(source.settings), int(_n(source.settings, "reward_cost", 300, 1, 1_000_000)),
                      picked=source.settings.get("reward_id"))  # the reward picked (None: the one made before)


def _tick(_api=None) -> None:
    read_chat()
    _keep_reward()
    for source in list(_SOURCES):
        source._next()


_TIMER: list = [None]


def _start_timer() -> None:
    try:
        from sprigcast import community

        _TIMER[0] = community.every(250, _tick)  # kept here: a QTimer nothing holds is collected
    except Exception:  # noqa: BLE001 (no app: tests call _tick themselves)
        log.debug("text to speech: no timer", exc_info=True)


_start_timer()


# Test Voice (the form's button) ----------------------------------------------------------------------------------

def test_voice(values: dict[str, Any], secrets: dict[str, str], dialog=None) -> None:
    """Says a line in the voice picked in the form, on your speakers (not on stream)."""
    settings = {**TextToSpeechSource.defaults, **values}
    from sprigcast.core import workers

    def say() -> None:
        try:
            samples, said_by = speak("Hello from SprigCast! This is how chat will sound.", settings, secrets)
        except Exception as exc:  # noqa: BLE001
            log.info("text to speech: test didn't speak (%s)", exc)
            return
        if said_by not in ENGINES:
            log.info("text to speech: the test used the backup voice (%s)", said_by)
        _play_here(samples)

    workers.run(say, name="text-to-speech-test")


def _play_here(samples: np.ndarray) -> None:
    from sprigcast.audio.monitor import Monitor

    monitor = Monitor()
    monitor.start()
    try:
        step = RATE // 50
        for at in range(0, len(samples), step):
            monitor.write(samples[at:at + step])
            time.sleep(step / RATE)
        time.sleep(0.3)
    finally:
        monitor.stop()


TextToSpeechSource.card_buttons = {"Voice": (("Test Voice", test_voice),)}


# Apps ----------------------------------------------------------------------------------------------------------

def _sources(api) -> list:
    if not any(s.kind == KIND for s in api.col.sources):
        raise ApiError("not_found", "Add Text to Speech first (+ → Plugins → Text to Speech).")
    return list(_SOURCES)


def _say(api, data):
    text = str(data.get("text") or "").strip()
    if not text:
        raise ApiError("bad_request", "text: what to say")
    sources = _sources(api)
    if not sources:
        raise ApiError("not_allowed", "Text to Speech isn't on air.")
    for source in sources:
        source.offer(clean(text, source.settings, []))
    return {"queued": True}


def _skip(api, data):
    for source in _sources(api):
        source.skip()
    return {}


def _clear(api, data):
    for source in _sources(api):
        source.clear()
    return {}


def _pause(api, data):
    _sources(api)
    _PAUSED[0] = True
    return {"paused": True}


def _resume(api, data):
    _sources(api)
    _PAUSED[0] = False
    return {"paused": False}


register_action("tts.say", "Say something out loud with Text to Speech.", {"text": "string"}, _say)
register_action("tts.skip", "Stop the line being said now.", {}, _skip)
register_action("tts.clear", "Drop every line waiting to be said.", {}, _clear)
register_action("tts.pause", "Hold the lines waiting (the one speaking finishes).", {}, _pause)
register_action("tts.resume", "Let the waiting lines be said again.", {}, _resume)


# Hotkeys (Settings → Hotkeys) -------------------------------------------------------------------------------------

def _toggle_pause(api, data):
    return (_resume if _PAUSED[0] else _pause)(api, data)


HOTKEYS = {
    "tts:skip": ("Text to Speech: Skip", _skip),
    "tts:pause": ("Text to Speech: Pause or Resume", _toggle_pause),
    "tts:clear": ("Text to Speech: Clear Waiting", _clear),
}


def _hotkeys(collection):
    if not any(s.kind == KIND for s in collection.sources):
        return []
    return [(hid, label) for hid, (label, _fn) in HOTKEYS.items()]


def _run_hotkey(api, hid):
    entry = HOTKEYS.get(hid)
    if entry is None:
        return None
    try:
        entry[1](api, {})
    except ApiError as exc:
        return exc.message
    return None


register_hotkeys(_hotkeys, _run_hotkey)


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------


def _previews(settings: dict[str, Any]) -> list[tuple[str, str]]:
    return [("short", "Short Message"), ("long", "Long Message")] if settings.get("show_card", False) else []


def _moment(settings, moment, _gone, detail, _size):
    text = ("Hello chat, the sloths say hi! I have been watching since the very first stream and this is still my "
            "favorite place to hang out") if moment == "long" else "Hello chat, the sloths say hi!"
    return paint_card(community.SAMPLE_NAMES[0], text, "", settings, detail)


moments.add(TextToSpeechSource, _previews, _moment)
