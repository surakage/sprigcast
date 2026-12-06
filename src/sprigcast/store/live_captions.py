"""Live captions: what you say, written on stream as you say it. Free, private and offline.

Add Live captions (+ → Plugins → Live captions): it gets a sprig of its own along the bottom of your bloom, in
every shape. Move or resize it like anything else.

How it works: a small speech model (Whisper tiny, about 31 MB, downloaded the first time captions go on air) turns
your mic into words in a helper program of its own (SprigCastCaptions, built on whisper.cpp), on two processor threads
at low priority, so the stream always comes first. Nothing leaves your PC and nothing costs money.

It listens only:
    while it's on air (in the bloom that's showing, not hidden): off air it stops, and a minute later the helper
    ends and its memory goes back to the system;
    to the sound you pick (Listen to, your mic to start), after its filters, as SprigCast already mixes it, so the
    mic is never opened twice;
    while that sound is unmuted: muted, nothing is heard and nothing is written.

Settings: Listen to, Language, Lines (1-3), Hide after (seconds of quiet before the words go), Save beside recordings
(a captions file, .srt, next to each recording, timed to it), and the Style tab's colours, font, text size and corners.

A SprigCast store plugin: add it from Tools → Plugin store.
"""

from __future__ import annotations

import collections
import hashlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

import numpy as np

from sprigcast.core import painted
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "live_captions", "name": "Live captions", "version": 6, "adds": "Source",
          "works_with": "Your mic",
          "about": "What you say, as captions on stream. Free, private and offline: it runs on your own PC.",
          "new": "Back, and much lighter: a 31 MB model in a small helper, captions files beside recordings."}

KIND = "live_captions"
W, H = 1600, 220
RATE = 16_000  # what the speech model hears
MIX_RATE = 48_000  # what SprigCast mixes at
PARK_SECONDS = 60.0  # off air this long: the helper ends
THREADS = 2
EXE = "SprigCastCaptions.exe" if sys.platform == "win32" else "SprigCastCaptions"
ENV_EXE = "SPRIGCAST_CAPTIONS_HELPER"  # the helper program, if not in the engine's captions folder (tests, source)
ENV_MODEL = "SPRIGCAST_CAPTIONS_MODEL"  # a model file already on disk (tests)
NO_SPEECH = 0.6  # above this, Whisper's "nobody is talking" wins and nothing is shown

# The speech models: whisper.cpp's tiny Whisper, 5-bit (MIT). English-only is sharper for English; the other speaks
# about a hundred languages. Pinned to one revision and checked by SHA-256, so the file is always the one tested.
MODEL_REV = "5359861c739e955e79d9a303bcbc70fb988958b1"  # checked by captions.yml on Windows, Mac and Linux
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/{rev}/{file}"
MODELS = {
    "en": ("ggml-tiny.en-q5_1.bin", 32_166_155, "c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b"),
    "multi": ("ggml-tiny-q5_1.bin", 32_152_673, "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7"),
}

LANGUAGES = (("en", "English"), ("auto", "Any (detect)"), ("ar", "Arabic"), ("zh", "Chinese"), ("nl", "Dutch"),
             ("fr", "French"), ("de", "German"), ("hi", "Hindi"), ("id", "Indonesian"), ("it", "Italian"),
             ("ja", "Japanese"), ("ko", "Korean"), ("pl", "Polish"), ("pt", "Portuguese"), ("ru", "Russian"),
             ("es", "Spanish"), ("sv", "Swedish"), ("tl", "Tagalog"), ("th", "Thai"), ("tr", "Turkish"),
             ("uk", "Ukrainian"), ("vi", "Vietnamese"))

HALLUCINATIONS = {"thank you.", "thank you", "thanks for watching!", "thanks for watching.", "you", "you.",
                  "bye.", "bye!", "so", "okay.", ".", "...", "[music]", "(music)", "[blank_audio]",
                  "subtitles by the amara.org community"}


# Where things are --------------------------------------------------------------------------------------------

def helper_path() -> Path | None:
    """SprigCastCaptions: SPRIGCAST_CAPTIONS_HELPER, else the captions folder beside the engine. None if missing."""
    override = os.environ.get(ENV_EXE)
    if override:
        return Path(override) if Path(override).is_file() else None
    try:
        from sprigcast import sprigcore

        path = Path(sprigcore.dll_path()).parent / "captions" / EXE
    except Exception:  # noqa: BLE001
        return None
    return path if path.is_file() else None


def models_folder() -> Path:
    from PySide6.QtCore import QStandardPaths

    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    return Path(base) / "speech"


def model_for(language: str) -> str:
    return "en" if language == "en" else "multi"


def model_file(which: str, folder: Path | None = None) -> Path:
    override = os.environ.get(ENV_MODEL)
    if override:
        return Path(override)
    return (folder or models_folder()) / MODELS[which][0]


def model_ready(which: str, folder: Path | None = None) -> bool:
    path = model_file(which, folder)
    return path.is_file() and (bool(os.environ.get(ENV_MODEL)) or path.stat().st_size == MODELS[which][1])


def fetch_model(which: str, folder: Path | None = None, progress: Callable[[int, int], None] | None = None,
                cancel: threading.Event | None = None, opener=urllib.request.urlopen) -> Path:
    """Download the model once (checked by SHA-256, written beside and moved into place whole)."""
    path = model_file(which, folder)
    if model_ready(which, folder):
        return path
    name, size, sha = MODELS[which]
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    digest = hashlib.sha256()
    done = 0
    with opener(MODEL_URL.format(rev=MODEL_REV, file=name), timeout=30) as answer, open(part, "wb") as out:
        while True:
            if cancel is not None and cancel.is_set():
                raise InterruptedError
            chunk = answer.read(1 << 16)
            if not chunk:
                break
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress is not None:
                progress(done, size)
    if done != size or digest.hexdigest() != sha:
        part.unlink(missing_ok=True)
        raise ValueError("the speech model didn't download whole")
    os.replace(part, path)
    return path


# Hearing: speech found in the sound ----------------------------------------------------------------------------

class Segmenter:
    """Finds speech in 16 kHz mono audio and hands it on as it goes.

    feed() returns events: ("partial", audio so far) every partial_every seconds while you talk, so captions keep
    up; ("final", the whole line) when you pause or it gets long. Quiet is told from speech by loudness against the
    room's own noise, which it keeps learning while you're quiet."""

    FRAME = 480  # 30 ms
    PREROLL = 10  # frames kept from before the speech started (300 ms), so first sounds aren't cut
    END_SILENCE = 0.6  # seconds of quiet that end a line
    MIN_SPEECH = 0.3  # seconds; shorter is a click or a cough

    def __init__(self, partial_every: float = 1.5, longest: float = 8.0):
        self.partial_every = partial_every
        self.longest = longest
        self.floor = 0.004
        self._left = np.zeros(0, np.float32)
        self._pre: list[np.ndarray] = []
        self._speech: list[np.ndarray] = []
        self._voiced = 0
        self._quiet = 0
        self._since_partial = 0

    @property
    def talking(self) -> bool:
        return bool(self._speech)

    def threshold(self) -> float:
        return max(0.01, self.floor * 3.0)

    def flush(self) -> list[tuple[str, np.ndarray]]:
        """The line so far as final (the mic was muted or captions went off air mid-sentence)."""
        events = []
        if self._speech and self._voiced >= self.MIN_SPEECH * RATE / self.FRAME:
            events.append(("final", np.concatenate(self._speech)))
        self._speech, self._voiced, self._quiet, self._pre = [], 0, 0, []
        self._left = np.zeros(0, np.float32)
        return events

    def feed(self, samples: np.ndarray) -> list[tuple[str, np.ndarray]]:
        events: list[tuple[str, np.ndarray]] = []
        data = np.concatenate([self._left, samples.astype(np.float32, copy=False)])
        whole = len(data) // self.FRAME * self.FRAME
        self._left = data[whole:]
        fps = RATE / self.FRAME
        for start in range(0, whole, self.FRAME):
            frame = data[start:start + self.FRAME]
            rms = float(np.sqrt(np.mean(frame * frame)))
            loud = rms > self.threshold()
            if not self._speech:
                if loud:
                    self._speech = [*self._pre, frame]
                    self._pre = []
                    self._voiced, self._quiet, self._since_partial = 1, 0, 0
                else:
                    self.floor = self.floor * 0.98 + min(rms, 0.05) * 0.02
                    self._pre.append(frame)
                    del self._pre[:-self.PREROLL]
                continue
            self._speech.append(frame)
            self._since_partial += 1
            if loud:
                self._voiced += 1
                self._quiet = 0
            else:
                self._quiet += 1
            if self._quiet >= self.END_SILENCE * fps or len(self._speech) >= self.longest * fps:
                if self._voiced >= self.MIN_SPEECH * fps:
                    keep = len(self._speech) - max(0, self._quiet - 8)  # leave a little quiet at the end
                    events.append(("final", np.concatenate(self._speech[:keep])))
                self._speech, self._voiced, self._quiet = [], 0, 0
            elif self.partial_every and self._since_partial >= self.partial_every * fps \
                    and self._voiced >= self.MIN_SPEECH * fps:
                self._since_partial = 0
                events.append(("partial", np.concatenate(self._speech)))
        return events


def to_speech_rate(block: np.ndarray) -> np.ndarray:
    """48 kHz stereo (as mixed) → 16 kHz mono: the two sides averaged, then every three samples averaged (the
    voice is far below 8 kHz, so that's all the filtering it needs)."""
    mono = block.mean(axis=1, dtype=np.float32) if block.ndim == 2 else block.astype(np.float32, copy=False)
    n = len(mono) // 3 * 3
    return mono[:n].reshape(-1, 3).mean(axis=1, dtype=np.float32)


class Ear:
    """What the mixer hands over for the chosen sound, kept for the listening thread. on_block runs on the mixer's
    thread: it only notes whether the sound is muted and keeps a copy (well under a millisecond)."""

    MOST = 12 * MIX_RATE // 1024  # about 12 seconds of blocks; older ones are dropped if the helper falls behind

    def __init__(self):
        self.blocks: collections.deque = collections.deque(maxlen=self.MOST)
        self.muted = False
        self.ready = threading.Event()

    def on_block(self, block: np.ndarray) -> None:
        silent = not block.size or not np.any(block)  # muted (volume 0, or the mute button): exact zeros
        self.muted = silent
        if not silent:
            self.blocks.append(np.array(block, dtype=np.float32, copy=True))
            self.ready.set()

    def take(self) -> np.ndarray | None:
        parts = []
        while self.blocks:
            try:
                parts.append(self.blocks.popleft())
            except IndexError:
                break
        return np.concatenate(parts) if parts else None


# The words -------------------------------------------------------------------------------------------------------

def cut_repeats(text: str) -> str:
    """The words once: a small model can get stuck saying the same sentence (or few words) over and over."""
    import re

    parts = [p for p in re.split(r"(?<=[.!?])\s+", text) if p]
    kept: list[str] = []
    for part in parts:
        said = " ".join(kept).lower()
        if not kept or part.strip(" .!?,").lower() not in said:  # said already (whole, or as part of a longer one)
            kept.append(part)
    words = " ".join(kept).split()
    for size in range(1, 6):  # "you can do for you can do for you can do for" → once
        i = 0
        out: list[str] = []
        while i < len(words):
            chunk = words[i:i + size]
            out.extend(chunk)
            j = i + size
            while words[j:j + size] == chunk and len(chunk) == size:
                j += size
            i = j
        words = out
    return " ".join(words)


def clean(text: str) -> str:
    text = cut_repeats(" ".join(text.split()))
    return "" if text.lower() in HALLUCINATIONS or (text.startswith("[") and text.endswith("]")) else text


def known_words(setting: str) -> list[str]:
    """The streamer's own names (Words To Know, commas between): channel, brand, game, friends."""
    return [w.strip() for w in str(setting or "").split(",") if w.strip()][:20]


def _letters(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def fix_words(text: str, known: list[str]) -> str:
    """Words the speech model heard close to one of the streamer's own names, in that name's spelling (V1 build 8:
    "SlothBloom" came out as "Slough Bloom"). One or two words heard together are tried against each name; only a
    near match (a few letters off, names of 5 letters or more) is changed, so ordinary words stay as said."""
    if not text or not known:
        return text
    import difflib

    names = [(name, _letters(name)) for name in known if len(_letters(name)) >= 5]
    if not names:
        return text
    words = text.split()
    out: list[str] = []
    i = 0
    while i < len(words):
        done = False
        for span in (2, 1):
            if i + span > len(words):
                continue
            heard = " ".join(words[i:i + span])
            core = heard.strip(".,!?;:\"'()")
            letters = _letters(core)
            if len(letters) < 5:
                continue
            for name, target in names:
                if letters == target and core == name:
                    break
                if abs(len(letters) - len(target)) <= 2 and \
                        difflib.SequenceMatcher(None, letters, target).ratio() >= 0.8:
                    # the name, with the punctuation that was around what was heard
                    start = heard.index(core) if core in heard else 0
                    out.append(heard[:start] + name + heard[start + len(core):])
                    i += span
                    done = True
                    break
            if done:
                break
        if not done:
            out.append(words[i])
            i += 1
    return " ".join(out)


def only_the_prompt(text: str, known: list[str]) -> bool:
    """The model said back the names it was told to expect and nothing else (it can, on a cough or a hum)."""
    said = [_letters(w) for w in text.replace(",", " ").split() if _letters(w)]
    names = {_letters(w) for name in known for w in name.split() if _letters(w)}
    return bool(said) and all(w in names for w in said)


class Board:
    """The words on the card: the last few things you said, then what you're saying now."""

    KEEP = 6

    def __init__(self):
        self.done: list[str] = []
        self.partial = ""
        self.changed = 0.0
        self.lock = threading.Lock()

    def say(self, text: str, final: bool, now: float, hide_after: float = 0.0) -> str:
        """`hide_after`: after that long quiet the card has cleared, so what's said next starts a fresh card (build
        47: the old lines came back with the new ones after every pause)."""
        with self.lock:
            text = clean(text)
            if hide_after > 0 and not self.partial and now - self.changed > hide_after:
                self.done = []
            if final:
                if text:
                    self.done = (self.done + [text])[-self.KEEP:]
                self.partial = ""
            else:
                self.partial = text
            self.changed = now
            return text

    def clear(self) -> None:
        with self.lock:
            self.done, self.partial = [], ""

    def text(self, now: float, hide_after: float) -> str:
        with self.lock:
            if hide_after > 0 and not self.partial and now - self.changed > hide_after:
                self.done = []  # the card cleared: nothing of it comes back
                return ""
            return " ".join([*self.done, self.partial]).strip()


def wrap(words: str, fits: Callable[[str], bool], lines: int) -> list[str]:
    """Break the words into lines that fit and keep the last `lines` of them (the newest words)."""
    out: list[str] = []
    line = ""
    for word in words.split():
        attempt = f"{line} {word}" if line else word
        if line and not fits(attempt):
            out.append(line)
            line = word
        else:
            line = attempt
    if line:
        out.append(line)
    return out[-max(1, lines):]


# Captions files beside recordings ---------------------------------------------------------------------------------

def srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


class SrtWriter:
    """One .srt beside each recording file, timed to the recording (paused time doesn't count): a video player
    shows it as subtitles, and video sites take it as captions. Written a line at a time, so a crash keeps
    what was said."""

    def __init__(self, paths: list[Path]):
        self.paths = [Path(p).with_suffix(".srt") for p in paths]
        self.count = 0
        self.last_end = 0.0

    def add(self, start: float, end: float, text: str) -> None:
        text = text.strip()
        if not text or end <= 0:
            return
        start = max(start, self.last_end, 0.0)
        end = max(end, start + 0.8)  # long enough to read
        self.last_end = end
        self.count += 1
        block = f"{self.count}\n{srt_time(start)} --> {srt_time(end)}\n{text}\n\n"
        for path in self.paths:
            try:
                with open(path, "a", encoding="utf-8") as out:
                    out.write(block)
            except OSError as exc:
                log.info("captions: couldn't write %s: %s", path.name, exc)


def first_files(session) -> list[Path]:
    """The first file of each picture a recording writes (where its .srt goes)."""
    paths = [Path(p) for p in (getattr(session, "paths", None) or [])]
    return [p for p in paths if " part " not in p.stem]


# The helper -------------------------------------------------------------------------------------------------------

class HelperGone(RuntimeError):
    pass


class Helper:
    """SprigCastCaptions, running: transcribe(audio) → (text, ms, no-speech chance)."""

    def __init__(self, exe: Path, model: Path, language: str, threads: int = THREADS, timeout: float = 60.0,
                 flash: bool = True, words: list[str] | None = None):
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        args = [str(exe), "--model", str(model), "--language", language, "--threads", str(threads),
                "--flash", "1" if flash else "0"]
        if words:  # the streamer's own names: the model expects them, so it spells them right more often
            args += ["--prompt", ", ".join(words) + "."]
        self.proc = subprocess.Popen(args,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     creationflags=flags)
        self._lock = threading.Lock()
        first = self._line(timeout)
        if not first.get("ready"):
            self.close()
            raise HelperGone(str(first.get("error") or "the helper didn't start"))
        self.system = str(first.get("system", ""))
        self.load_ms = int(first.get("load_ms", 0) or 0)

    def _line(self, timeout: float) -> dict:
        got: list[bytes] = []
        reader = threading.Thread(target=lambda: got.append(self.proc.stdout.readline()), daemon=True)
        reader.start()
        reader.join(timeout)
        if not got or not got[0]:
            self.close()
            raise HelperGone("the helper stopped answering")
        try:
            return json.loads(got[0].decode("utf-8", "replace"))
        except ValueError as exc:
            raise HelperGone("the helper said something odd") from exc

    def transcribe(self, audio: np.ndarray, timeout: float = 30.0) -> tuple[str, int, float]:
        data = np.ascontiguousarray(audio, dtype="<f4")
        with self._lock:
            try:
                self.proc.stdin.write(b"SCAU" + len(data).to_bytes(4, "little") + data.tobytes())
                self.proc.stdin.flush()
            except (OSError, ValueError) as exc:
                raise HelperGone("the helper ended") from exc
            answer = self._line(timeout)
        return str(answer.get("text", "")), int(answer.get("ms", 0) or 0), float(answer.get("no_speech", 0) or 0)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def close(self) -> None:
        proc = self.proc
        try:
            if proc.poll() is None:
                try:
                    proc.stdin.write(b"SCAU" + (0).to_bytes(4, "little"))
                    proc.stdin.flush()
                    proc.stdin.close()
                except (OSError, ValueError):
                    pass
                try:
                    proc.wait(2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:  # noqa: BLE001
            log.debug("captions: closing the helper", exc_info=True)


# Drawing -----------------------------------------------------------------------------------------------------------

def _sounds() -> list[tuple[str, str]]:
    from sprigcast.audio import listen

    return [("", "My mic"), *listen.sounds()]


def paint(words: str, settings: dict[str, Any], detail: float = 1.0):
    """The captions card: the newest lines that fit, in the Style tab's look. Nothing said: a clear frame."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QFontMetricsF, QImage, QPainter

    from sprigcast.core import style

    look = style.resolve(settings, LiveCaptionsSource.defaults)
    scale = max(0.25, min(2.0, float(detail or 1.0)))
    w, h = max(1, int(W * scale)), max(1, int(H * scale))
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    if not words:
        return image
    lines = max(1, min(3, int(settings.get("lines", 2) or 2)))
    pad = 28 * scale
    size = (h - pad * 2) / lines * 0.78
    font = style.qfont(look, size)
    metrics = QFontMetricsF(font)
    room = w - pad * 2 - 24 * scale
    shown = wrap(words, lambda line: metrics.horizontalAdvance(line) <= room, lines)
    line_h = metrics.height()
    text_w = max(metrics.horizontalAdvance(line) for line in shown)
    box_w = min(w, text_w + pad * 2 + 24 * scale)
    box_h = min(h, line_h * len(shown) + pad * 2 - 8 * scale)
    rect = QRectF((w - box_w) / 2, h - box_h, box_w, box_h)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    style.draw_card(p, rect, 22 * scale, look)
    p.setFont(font)
    p.setPen(style.qcolor(look.text))
    y = rect.top() + (box_h - line_h * len(shown)) / 2
    for line in shown:
        p.drawText(QRectF(rect.left(), y, rect.width(), line_h), int(Qt.AlignmentFlag.AlignCenter), line)
        y += line_h
    p.end()
    return image


# The source --------------------------------------------------------------------------------------------------------

@register(KIND)
class LiveCaptionsSource(Source):
    label = "Live captions"
    defaults = {"listen_to": "", "language": "en", "lines": 2, "hide_after": 4.0, "save_srt": True,
                "player_cc": True, "words_to_know": "SprigCast, SlothBloom", "on_screen": True,
                "text_color": "#f2f7f3", "card_color": "#151c19d9", "accent_color": "#4fd88f", "font": "",
                "text_scale": 100, "corners": "leaf", "custom_look": ""}
    choices = {
        "listen_to": _sounds,
        "language": LANGUAGES,
        "lines": ((1, "1"), (2, "2"), (3, "3")),
    }
    sleeps = True  # off air it stops listening; a minute later the helper ends too
    sharp = True  # drawn at the size it's shown
    own_sprig = (W, H)
    own_sprig_corner = "bottom_center"
    channel_order = painted.Frame.channel_order

    def __init__(self, source_id: str, settings: dict[str, Any]):
        super().__init__(source_id, settings)
        self._frame = painted.Frame()
        self._card = painted.Aside(self._frame)
        self.board = Board()
        self.ear = Ear()
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._want = threading.Event()
        self._halt: threading.Event | None = None
        self._dead = False
        self._heard: str | None = None  # the sound id listened to now
        self._helper: Helper | None = None
        self._helper_key: tuple | None = None
        self._srt: SrtWriter | None = None
        self._srt_session = None
        self._hidden = False
        self._cc_on = False  # this one told cc608 the stream carries closed captions
        self.status = "ok"

    @property
    def size(self) -> tuple[int, int]:
        return W, H

    # On air only -----------------------------------------------------------------------------------------------

    def start(self) -> None:
        self._listen()

    def wake(self) -> None:
        self._card.forget()
        if not self._hidden:
            self._listen()

    def sleep(self) -> None:
        self._quiet()
        self._frame.release()

    def set_hidden(self, hidden: bool) -> None:
        self._hidden = hidden
        if hidden:
            self._quiet()
        else:
            self._listen()

    def stop(self) -> None:
        with self._lock:
            self._dead = True
        self._quiet()
        self._want.set()  # wakes a parked thread so it sees it's done
        with self._lock:
            worker = self._worker
        if worker is None:
            self._drop_helper()

    def update(self, settings: dict[str, Any]) -> None:
        keys = ("listen_to", "language", "words_to_know")
        before = {k: self.settings.get(k) for k in keys}
        super().update(settings)
        self._card.forget()
        if {k: settings.get(k) for k in keys} != before and self._want.is_set():
            self._quiet()
            self._listen()

    def _sound(self) -> str:
        chosen = str(self.settings.get("listen_to") or "")
        if chosen:
            return chosen
        from sprigcast.audio import listen

        for sid, _name in listen.sounds():  # "My mic": the first mic SprigCast mixes
            if "mic" in sid.lower():
                return sid
        return listen.MIX

    def _listen(self) -> None:
        from sprigcast.audio import listen

        with self._lock:
            if self._dead:
                return
            if self._halt is None or self._halt.is_set():
                self._halt = threading.Event()
            sound = self._sound()
            if self._heard != sound:
                if self._heard is not None:
                    listen.remove(self._heard, self.ear.on_block)
                listen.add(sound, self.ear.on_block)
                self._heard = sound
            self._want.set()
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._life, name=f"captions-{self.id}", daemon=True)
                self._worker.start()

    def _quiet(self) -> None:
        from sprigcast.audio import listen

        with self._lock:
            self._want.clear()
            if self._halt is not None:
                self._halt.set()
            if self._heard is not None:
                listen.remove(self._heard, self.ear.on_block)
                self._heard = None
            if not self._dead:
                self.status = "paused"
        self.ear.blocks.clear()
        self.ear.ready.set()
        self.board.clear()
        if self._cc_on:
            from sprigcast.output import cc608

            self._cc_on = False
            cc608.wanted(False)

    def _drop_helper(self) -> None:
        helper, self._helper, self._helper_key = self._helper, None, None
        if helper is not None:
            helper.close()

    def _life(self) -> None:
        try:
            while True:
                with self._lock:
                    if self._dead:
                        return
                    halt = self._halt if self._want.is_set() else None
                if halt is None or halt.is_set():
                    if not self._want.wait(PARK_SECONDS):
                        with self._lock:
                            if not self._want.is_set():
                                self._worker = None
                                return
                    continue
                self._run(halt)
                halt.wait()
        finally:
            with self._lock:
                if self._worker is threading.current_thread():
                    self._worker = None
            self._drop_helper()

    # The listening thread ----------------------------------------------------------------------------------------

    def _get_helper(self, stop: threading.Event) -> Helper | None:
        exe = helper_path()
        if exe is None:
            self.status = "Captions aren't in this SprigCast build"
            return None
        language = str(self.settings.get("language", "en") or "en")
        which = model_for(language)
        words = known_words(self.settings.get("words_to_know", ""))
        key = (str(exe), which, language, tuple(words))
        if self._helper is not None and self._helper_key == key and self._helper.alive():
            return self._helper
        self._drop_helper()
        if not model_ready(which):
            def progress(done: int, total: int) -> None:
                self.status = f"Getting the speech model ({done * 100 // max(1, total)}%)"

            progress(0, 1)
            fetch_model(which, progress=progress, cancel=stop)
        self.status = "Loading the speech model"
        helper = Helper(exe, model_file(which), language, words=words)
        log.info("captions: ready in %d ms (%s)", helper.load_ms, helper.system.strip()[:120])
        self._helper, self._helper_key = helper, key
        return helper

    def _srt_for_now(self):
        """The captions file for the recording running now, if Save beside recordings is on."""
        if not self.settings.get("save_srt", True):
            return None
        from sprigcast import plugin_hooks

        session = plugin_hooks.output_session("record")
        if session is None:
            self._srt, self._srt_session = None, None
            return None
        if session is not self._srt_session:
            self._srt_session = session
            files = first_files(session)
            self._srt = SrtWriter(files) if files else None
        return self._srt

    def _run(self, stop: threading.Event) -> None:
        try:
            helper = self._get_helper(stop)
        except InterruptedError:
            return
        except Exception as exc:  # noqa: BLE001
            log.warning("captions: couldn't get ready: %s", exc)
            self.status = "Couldn't get the speech model. Check your internet and try again" \
                if isinstance(exc, (OSError, ValueError)) and not isinstance(exc, HelperGone) \
                else "Couldn't start captions"
            return
        if helper is None or stop.is_set():
            return
        segmenter = Segmenter()
        keeps_up = True  # partial lines only while the PC turns speech into words well ahead of time
        self.status = "Listening"
        if self.settings.get("player_cc", True):
            from sprigcast.output import cc608

            self._cc_on = True
            cc608.wanted(True)
        while not stop.is_set():
            self.ear.ready.wait(0.25)
            self.ear.ready.clear()
            if self.settings.get("player_cc", True):
                from sprigcast.output import cc608

                cc608.clear(float(self.settings.get("hide_after", 4.0) or 4.0))
            if stop.is_set():
                break
            block = self.ear.take()
            events: list[tuple[str, np.ndarray]] = []
            if block is not None:
                events = segmenter.feed(to_speech_rate(block))
            elif self.ear.muted and segmenter.talking:
                events = segmenter.flush()  # muted mid-sentence: what was said so far, then nothing
            finals = [audio for kind, audio in events if kind == "final"]
            latest = next((audio for kind, audio in reversed(events) if kind == "partial"), None)
            jobs = [(a, True) for a in finals]
            if latest is not None and not finals and keeps_up:
                jobs.append((latest, False))
            for audio, final in jobs:
                if stop.is_set():
                    break
                said_at = time.monotonic()
                try:
                    text, ms, no_speech = helper.transcribe(audio)
                except HelperGone as exc:
                    log.warning("captions: %s; starting it again", exc)
                    self.status = "Captions hit a problem; trying again"
                    try:
                        helper = self._get_helper(stop)
                    except Exception:  # noqa: BLE001
                        return
                    if helper is None:
                        return
                    continue
                seconds = len(audio) / RATE
                keeps_up = ms < seconds * 1000 * 0.35
                if no_speech > NO_SPEECH:
                    text = ""
                known = known_words(self.settings.get("words_to_know", ""))
                if known and only_the_prompt(text, known):
                    text = ""
                text = fix_words(text, known)
                if stop.is_set():
                    break
                shown = self.board.say(text, final, time.monotonic(),
                                       float(self.settings.get("hide_after", 4.0) or 0.0))
                self.status = "Listening"
                if self.settings.get("player_cc", True):  # the CC button in YouTube's and Facebook's players
                    from sprigcast.output import cc608

                    if final:
                        cc608.say(shown)  # the words not sent yet (and the next line starts afresh)
                    elif shown:
                        cc608.hearing(shown)  # the words that have settled go out now, not at the line's end
                if final and shown:
                    writer = self._srt_for_now()
                    if writer is not None:
                        elapsed = float(getattr(self._srt_session, "elapsed", 0.0) or 0.0)
                        end = elapsed - (time.monotonic() - said_at)
                        writer.add(end - seconds, end, shown)

    # Drawing -----------------------------------------------------------------------------------------------------

    def video_frame(self) -> np.ndarray | None:
        hide_after = float(self.settings.get("hide_after", 4.0) or 0.0)
        words = self.board.text(time.monotonic(), hide_after) if self.settings.get("on_screen", True) else ""
        from sprigcast.core import style

        look = style.resolve(self.settings, self.defaults)
        key = (words, self.detail, int(self.settings.get("lines", 2) or 2), look.key)
        return self._card.picture(key, paint, words, dict(self.settings), self.detail)
