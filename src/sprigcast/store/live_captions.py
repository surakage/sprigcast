"""Live Captions: what you say, written on stream as you say it. Free, private and offline.

Add Live Captions (+ → Plugins → Live Captions): it gets a sprig of its own along the bottom of your bloom, in
every shape. Move or resize it like anything else.

How it works: a small speech model (Whisper tiny, about 31 MB, downloaded the first time captions go on air) turns
your mic into words in a helper program of its own (SprigCastCaptions, built on whisper.cpp), on two processor threads
at low priority, so the stream always comes first. Nothing leaves your PC and nothing costs money.

It listens only:
    while it's on air (in the bloom that's showing, not hidden): off air it stops, and a minute later the helper
    ends and its memory goes back to the system; on air but with nobody to see it (not live, not recording, no app
    on SprigCast Camera) for 5 minutes, it rests the same way until one starts (a clip kept ready doesn't count:
    a clip saved while it rests has no captions);
    to the sound you pick (Listen to, your mic to start), after its filters, as SprigCast already mixes it, so the
    mic is never opened twice;
    while that sound is unmuted: muted, nothing is heard and nothing is written.

Settings: Listen to, Language, Lines (1-3), Words per line, Place, All caps, Hide after (seconds of quiet before the
words go), Save beside recordings (a captions file, .srt, next to each recording, timed to it), and the Style tab: a
Caption style to start from (CAPTION_STYLES: Leaf, Broadcast, Soft Box, Film, Word Pop, Karaoke, Bubble, Accent Bar),
colours (the newest word lit, said words kept lit), box opacity, outline, shadow, font, weight, text size (and its
size on a vertical canvas), corners and an accent bar. The pop-up's Preview shows a sample line, never listening.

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

from sprigcast.core import moments, painted
from sprigcast.core.painted import Clear
from sprigcast.core.source import Source, register

log = logging.getLogger(__name__)

PLUGIN = {"id": "live_captions", "name": "Live Captions", "version": 80, "adds": "Source",
          "works_with": "Your mic",
          "needs": ("A microphone",),
          "download": "Speech model, 32 MB, the first time captions go on air (60 MB for Sharper)",
          "about": "What you say, as captions on stream. Free, private and offline: it runs on your own computer.",
          "new": "Pick a Look is shorter: weight, outline, shadow, box opacity and accent colors are under Advanced. "
                 "Before: The captions' settings have clearer names, and colors sit in Pick a Look. "
                 "Before: On Screen named a step, a card and a switch."}

KIND = "live_captions"
W, H = 1600, 220
TALL_W, TALL_H = 1000, 340  # a vertical canvas's own card (tall_twin): fewer words a line, so they show bigger
_LEADERS: dict[str, "LiveCaptionsSource"] = {}  # running captions by id: a vertical twin reads its leader's words
RATE = 16_000  # what the speech model hears
MIX_RATE = 48_000  # what SprigCast mixes at
PARK_SECONDS = 60.0  # off air this long: the helper ends
REST_AFTER_S = 300.0  # on screen but not in use this long: it stops listening (then the helper ends)
RESTING = "Resting: listens again when you go live, record or an app uses SprigCast Camera"
THREADS = 2
EXE = "SprigCastCaptions.exe" if sys.platform == "win32" else "SprigCastCaptions"
ENV_EXE = "SPRIGCAST_CAPTIONS_HELPER"  # the helper program, if not in the engine's captions folder (tests, source)
ENV_MODEL = "SPRIGCAST_CAPTIONS_MODEL"  # a model file already on disk (tests)
DRAFT_ID = "pop-up-preview"  # app/source_preview.py's draft leaf: shows a sample line, never listens
NO_SPEECH = 0.6  # above this, Whisper's "nobody is talking" wins and nothing is shown...
SURE_NO_SPEECH = 0.85  # ...unless it heard a real sentence (3+ words): the tiny model often doubts soft talking,
# and the made-up lines it says to silence are caught by Board (user 2026-12-25 "sometimes don't register")
LOG_EVERY = 60.0  # seconds: one line in the log about what captions heard and left out, when anything happened


def doubted(text: str, no_speech: float) -> bool:
    """Whisper thinks nobody talked: leave the words out. A short guess is left out from NO_SPEECH; a real
    sentence only when Whisper is very sure (SURE_NO_SPEECH)."""
    if no_speech <= NO_SPEECH:
        return False
    return no_speech > SURE_NO_SPEECH or len(text.split()) < 3

# The speech models: whisper.cpp's tiny Whisper, 5-bit (MIT). English-only is sharper for English; the other speaks
# about a hundred languages. Pinned to one revision and checked by SHA-256, so the file is always the one tested.
MODEL_REV = "5359861c739e955e79d9a303bcbc70fb988958b1"  # checked by captions.yml on Windows, Mac and Linux
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/{rev}/{file}"
MODELS = {
    "en": ("ggml-tiny.en-q5_1.bin", 32_166_155, "c77c5766f1cef09b6b7d47f21b546cbddd4157886b3b5d6d4f709e91e66c7c2b"),
    "multi": ("ggml-tiny-q5_1.bin", 32_152_673, "818710568da3ca15689e31a743197b520007872ff9576237bda97bd1b469c3d7"),
    # Sharper (a choice, off by default: about 1.7 times tiny's work in CI, for stronger PCs; user 2026-12-06)
    "base-en": ("ggml-base.en-q5_1.bin", 59_721_011,
                "4baf70dd0d7c4247ba2b81fafd9c01005ac77c2f9ef064e00dcf195d0e2fdd2f"),
    "base-multi": ("ggml-base-q5_1.bin", 59_707_625,
                   "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"),
}
MODEL_SIZES = (("tiny", "Light"), ("base", "Sharper (stronger PCs)"))
TOO_SLOW = 0.8  # Sharper taking longer than this share of the speech's own length...
TOO_SLOW_TIMES = 3  # ...this many lines in a row goes back to Light, so captions never fall behind or load the PC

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


def model_for(language: str, size: str = "tiny") -> str:
    which = "en" if language == "en" else "multi"
    return f"base-{which}" if size == "base" else which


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
    MIN_SPEECH = 0.2  # seconds; shorter is a click or a cough (0.3 dropped a quick "yes" or "no", user 2026-12-25)
    # (user 2026-12-25 "sometimes don't register I am talking") the room's noise is the QUIETEST moment of the last
    # few seconds (the gaps between words count, the words don't): before, every quiet frame pulled it up, so soft
    # talking under the line (or a fan, music, a game in the mic) lifted the line over the voice, and then nothing
    # was heard at all. Followed fast when the room gets quieter, a little slower when it gets louder.
    WINDOW = 100  # frames (3 s) the quietest moment is taken from
    RISE, FALL = 0.05, 0.3
    WARM_UP = 10  # frames (300 ms) heard before a line can start: the room's noise first, so it isn't a line
    OVER = 2.2  # speech is this many times the room's noise (about 7 dB)...
    LEAST, MOST = 0.006, 0.03  # ...but never under -44 dBFS (hiss) or over -30 dBFS (a soft voice still counts)
    KEEP_GOING = 0.6  # mid-line, a softer sound still counts as voice (the ends of words, a quiet syllable)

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
        self._recent: collections.deque = collections.deque(maxlen=self.WINDOW)
        self.lines = 0  # lines handed on, and short sounds left out (the log's minute line)
        self.too_short = 0

    @property
    def talking(self) -> bool:
        return bool(self._speech)

    @property
    def speaking(self) -> bool:
        """Talking, and for long enough that it's no click or cough."""
        return self.talking and self._voiced >= self.MIN_SPEECH * RATE / self.FRAME

    def threshold(self) -> float:
        return min(self.MOST, max(self.LEAST, self.floor * self.OVER))

    def _learn(self, rms: float) -> None:
        self._recent.append(rms)
        quietest = min(self._recent)
        if len(self._recent) <= self.WARM_UP:  # the first moments: the room as it is, at once
            self.floor = min(quietest, self.MOST)
            return
        pace = self.FALL if quietest < self.floor else self.RISE
        self.floor += (min(quietest, self.MOST) - self.floor) * pace

    def flush(self) -> list[tuple[str, np.ndarray]]:
        """The line so far as final (the mic was muted or captions went off air mid-sentence)."""
        events = []
        if self._speech and self._voiced >= self.MIN_SPEECH * RATE / self.FRAME:
            events.append(("final", np.concatenate(self._speech)))
            self.lines += 1
        elif self._speech:
            self.too_short += 1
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
            line = self.threshold()
            self._learn(rms)  # every frame: a room that was louder all along is learnt mid-line too
            if not self._speech:
                if rms > line and len(self._recent) > self.WARM_UP:
                    self._speech = [*self._pre, frame]
                    self._pre = []
                    self._voiced, self._quiet, self._since_partial = 1, 0, 0
                else:
                    self._pre.append(frame)
                    del self._pre[:-self.PREROLL]
                continue
            self._speech.append(frame)
            self._since_partial += 1
            if rms > line * self.KEEP_GOING:
                self._voiced += 1
                self._quiet = 0
            else:
                self._quiet += 1
            if self._quiet >= self.END_SILENCE * fps or len(self._speech) >= self.longest * fps:
                if self._voiced >= self.MIN_SPEECH * fps:
                    keep = len(self._speech) - max(0, self._quiet - 8)  # leave a little quiet at the end
                    events.append(("final", np.concatenate(self._speech[:keep])))
                    self.lines += 1
                else:
                    self.too_short += 1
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
    MUTED_AFTER = 2 * MIX_RATE // 1024  # about 2 seconds of exact zeros in a row: muted, not a pause

    def __init__(self):
        self.blocks: collections.deque = collections.deque(maxlen=self.MOST)
        self.muted = False
        self._zeros = 0
        self.dropped = 0
        self.ready = threading.Event()

    def on_block(self, block: np.ndarray) -> None:
        # Muted (volume 0, or the mute button) is exact zeros for a while. A short run of exact zeros is the gap
        # between words from a mic that cleans its own sound (NVIDIA Broadcast, Krisp, a noise gate): the user's PC,
        # 2026-12-25. Those zeros were taken as "muted", so each pause cut the line off mid-sentence and short pieces
        # were dropped. Now they are kept as quiet, and only MUTED_AFTER of them in a row means muted.
        silent = not block.size or not np.any(block)
        self._zeros = self._zeros + 1 if silent else 0
        self.muted = self._zeros >= self.MUTED_AFTER
        if self.muted:
            return
        if len(self.blocks) == self.blocks.maxlen:
            self.dropped += 1  # the listening thread fell behind: the oldest sound is lost (logged)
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


def _heard() -> dict:
    return {"since": time.monotonic(), "lines": 0, "shown": 0, "doubted": 0, "last_doubted": "", "prompt": 0,
            "slowest": 0, "lost_from": 0, "short_from": 0}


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
    FRESH_AFTER = 1.5  # seconds of quiet between two things said that start a fresh card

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
            elif text and not self.partial and self.done and (
                    self.done[-1].endswith((".", "!", "?")) or now - self.changed >= self.FRESH_AFTER):
                # A new sentence, or words after a short breath, start a fresh card: with short gaps the card
                # kept the old words in front of the new ones (Dew and the user, build 48: "not as clean").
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

    def parts(self, now: float, hide_after: float) -> tuple[str, str]:
        """(what's been said, what's still being heard): the card colours them apart (word_fill)."""
        with self.lock:
            if hide_after > 0 and not self.partial and now - self.changed > hide_after:
                self.done = []
                return "", ""
            return " ".join(self.done).strip(), self.partial.strip()

    def text(self, now: float, hide_after: float) -> str:
        with self.lock:
            if hide_after > 0 and not self.partial and now - self.changed > hide_after:
                self.done = []  # the card cleared: nothing of it comes back
                return ""
            return " ".join([*self.done, self.partial]).strip()


def wrap(words: str, fits: Callable[[str], bool], lines: int, per_line: int = 0) -> list[str]:
    """Break the words into lines that fit (and hold at most `per_line` words, 0: as many as fit) and keep the last
    `lines` of them (the newest words)."""
    out: list[str] = []
    line: list[str] = []
    for word in words.split():
        full = bool(per_line) and len(line) >= per_line
        if line and (full or not fits(" ".join([*line, word]))):
            out.append(" ".join(line))
            line = []
        line.append(word)
    if line:
        out.append(" ".join(line))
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

    return [("", "My Mic"), *listen.sounds()]


# Caption styles: ready-made looks (the Style tab's Looks and V1's tiles), each the settings it writes. Sizes are
# as at a 30 px font (outline, corner_sizes) and scale with the words.
CAPTION_STYLES: dict[str, dict[str, Any]] = {
    "leaf": {"caption_style": "leaf", "text_color": "#f2f7f3", "word_color": "#4fd88f", "word_on": True,
             "word_fill": False, "card_color": "#151c19", "box_opacity": 85, "text_outline": 0, "text_shadow": False,
             "all_caps": False, "font": "", "font_weight": 900, "corners": "leaf", "corner_sizes": "",
             "bar_color": "", "words_per_line": 7, "lines": 2},
    "broadcast": {"caption_style": "broadcast", "text_color": "#ffffff", "word_color": "#ffffff", "word_on": False,
                  "word_fill": False, "card_color": "#000000", "box_opacity": 100, "text_outline": 0,
                  "text_shadow": False, "all_caps": False, "font": "Courier New", "font_weight": 700,
                  "corners": "square", "corner_sizes": "0 0 0 0", "bar_color": "", "words_per_line": 8, "lines": 2},
    "soft_box": {"caption_style": "soft_box", "text_color": "#ffffff", "word_color": "#ffe066", "word_on": False,
                 "word_fill": False, "card_color": "#080808", "box_opacity": 75, "text_outline": 0,
                 "text_shadow": False, "all_caps": False, "font": "", "font_weight": 700, "corners": "round",
                 "corner_sizes": "8 8 8 8", "bar_color": "", "words_per_line": 8, "lines": 2},
    "film": {"caption_style": "film", "text_color": "#ffffff", "word_color": "#ffffff", "word_on": False,
             "word_fill": False, "card_color": "#000000", "box_opacity": 0, "text_outline": 0, "text_shadow": True,
             "all_caps": False, "font": "", "font_weight": 800, "corners": "square", "corner_sizes": "",
             "bar_color": "", "words_per_line": 9, "lines": 2},
    "word_pop": {"caption_style": "word_pop", "text_color": "#ffffff", "word_color": "#ffd400", "word_on": True,
                 "word_fill": False, "card_color": "#000000", "box_opacity": 0, "text_outline": 5,
                 "text_shadow": True, "all_caps": True, "font": "", "font_weight": 900, "corners": "square",
                 "corner_sizes": "", "bar_color": "", "words_per_line": 2, "lines": 1},
    "karaoke": {"caption_style": "karaoke", "text_color": "#9fb3a7", "word_color": "#ffffff", "word_on": True,
                "word_fill": True, "card_color": "#0b1a12", "box_opacity": 60, "text_outline": 2,
                "text_shadow": False, "all_caps": False, "font": "", "font_weight": 900, "corners": "round",
                "corner_sizes": "12 12 12 12", "bar_color": "", "words_per_line": 6, "lines": 1},
    "bubble": {"caption_style": "bubble", "text_color": "#16211b", "word_color": "#2fbf71", "word_on": True,
               "word_fill": False, "card_color": "#f2f7f3", "box_opacity": 96, "text_outline": 0,
               "text_shadow": False, "all_caps": False, "font": "", "font_weight": 800, "corners": "round",
               "corner_sizes": "18 18 18 4", "bar_color": "", "words_per_line": 7, "lines": 2},
    "accent_bar": {"caption_style": "accent_bar", "text_color": "#f2f7f3", "word_color": "#b18cff", "word_on": True,
                   "word_fill": False, "card_color": "#1b1530", "box_opacity": 90, "text_outline": 0,
                   "text_shadow": False, "all_caps": False, "font": "", "font_weight": 800, "corners": "round",
                   "corner_sizes": "4 12 12 4", "bar_color": "#9b6bff", "words_per_line": 7, "lines": 2},
}
STYLE_NAMES = {"leaf": "Leaf", "broadcast": "Broadcast", "soft_box": "Soft Box", "film": "Film",
               "word_pop": "Word Pop", "karaoke": "Karaoke", "bubble": "Bubble", "accent_bar": "Accent Bar"}
PLACES = (("tl", "Top Left"), ("tc", "Top"), ("tr", "Top Right"), ("ml", "Left"), ("mc", "Middle"),
          ("mr", "Right"), ("bl", "Bottom Left"), ("bc", "Bottom"), ("br", "Bottom Right"))
SAMPLE_SAID = "Welcome back to the garden everyone, tonight we are planting"
SAMPLE_HEARING = "a brand new build"
FONT_PX = 30.0  # the size CAPTION_STYLES' outline and corner sizes are given at
# A portrait canvas is about half as wide as a landscape one: at the default 160% the vertical words came out ~100 px
# on a 1080-wide canvas, three times the horizontal's share of the width, and ran over the name tags (user
# 2026-12-17). Now 160% gives the horizontal card's own pixel size (~61 px), still bigger for its width.
TALL_TEXT = 0.6


def _corner_sizes(text: Any) -> tuple[float, float, float, float] | None:
    try:
        parts = [max(0.0, float(v)) for v in str(text or "").replace("px", " ").split()]
    except ValueError:
        return None
    if not parts:
        return None
    while len(parts) < 4:
        parts.append(parts[-1] if len(parts) != 3 else parts[1])
    return tuple(parts[:4])  # type: ignore[return-value]


def _colours(said: str, hearing: str, settings: dict[str, Any], text: str) -> list[tuple[str, str]]:
    """Each word with its colour: the newest one lit (word_on), and with word_fill what's been said stays lit while
    what's still being heard is in the text colour."""
    from sprigcast.core import style

    word = style.colour(settings.get("word_color")) or text
    on, fill = bool(settings.get("word_on", True)), bool(settings.get("word_fill", False))
    done, heard = said.split(), hearing.split()
    out = [(w, word if fill else text) for w in done] + [(w, text) for w in heard]
    if on and out:
        out[-1] = (out[-1][0], word)
    return out


BACKDROP = "#1d2a33"  # behind the Preview's sample: a stream-like dark, so box-less looks read in Light mode too


def paint(words: str, settings: dict[str, Any], detail: float = 1.0, hearing: str = "", backdrop: str = ""):
    """The captions card: the newest lines that fit, in the chosen caption style. `words` is what's been said,
    `hearing` what's still being heard (partial). Nothing said: a clear frame."""
    import dataclasses

    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

    from sprigcast.core import style

    tall = bool(settings.get("_tall"))
    if tall:  # a vertical canvas's twin: its own text size
        settings = {**settings, "text_scale": settings.get("text_scale_tall", 160)}
    look = style.resolve(settings, LiveCaptionsSource.defaults)
    scale = max(0.25, min(2.0, float(detail or 1.0)))
    w, h = max(1, int((TALL_W if tall else W) * scale)), max(1, int((TALL_H if tall else H) * scale))
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(backdrop) if backdrop else QColor(0, 0, 0, 0))
    caps = bool(settings.get("all_caps", False))
    said, hearing = (words.upper(), hearing.upper()) if caps else (words, hearing)
    if not (said or hearing):
        return image
    lines = max(1, min(3, int(settings.get("lines", 2) or 2)))
    per_line = max(0, min(20, int(settings.get("words_per_line", 0) or 0)))
    pad = 28 * scale
    size = (h - pad * 2) / lines * 0.78
    if tall:  # text_scale_tall (160%) is against the wide card's size, scaled for a portrait canvas (TALL_TEXT)
        size = (H * scale - pad * 2) / lines * 0.78 * TALL_TEXT
    weight = int(settings.get("font_weight", 900) or 900)
    font = style.qfont(look, size, QFont.Weight(max(100, min(900, round(weight / 100) * 100))))
    font_px = font.pixelSize()
    em = font_px / FONT_PX
    bar_w = 0.3 * font_px if style.colour(settings.get("bar_color")) else 0.0
    metrics = QFontMetricsF(font)
    room = w - pad * 2 - 24 * scale - bar_w
    coloured = _colours(said, hearing, settings, look.text)
    shown = wrap(" ".join(word for word, _ in coloured), lambda line: metrics.horizontalAdvance(line) <= room,
                 lines, per_line)
    coloured = coloured[len(coloured) - sum(len(line.split()) for line in shown):]  # the words that show
    line_h = metrics.height()
    text_w = max(metrics.horizontalAdvance(line) for line in shown)
    opacity = max(0, min(100, int(settings.get("box_opacity", 85) if settings.get("box_opacity") is not None
                                  else 85)))
    box_w = min(w, text_w + pad * 2 + 24 * scale + bar_w)
    box_h = min(h, line_h * len(shown) + pad * 2 - 8 * scale)
    place = str(settings.get("place") or "bc")
    vertical, across = (place + "bc")[0], (place + "bc")[1]
    x = {"l": 0.0, "r": w - box_w}.get(across, (w - box_w) / 2)
    y = {"t": 0.0, "m": (h - box_h) / 2}.get(vertical, h - box_h)
    rect = QRectF(x, y, box_w, box_h)
    try:  # read before painting: a bad value raised mid-paint left the painter open, which crashes Qt
        stroke = max(0.0, min(8.0, float(settings.get("text_outline", 0) or 0))) * em * 2 / 3
    except (TypeError, ValueError):
        stroke = 0.0
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    if opacity > 0:
        card = QColor(style.qcolor(look.card))
        card.setAlpha(round(255 * opacity / 100))
        sizes = _corner_sizes(settings.get("corner_sizes"))
        drawn = dataclasses.replace(look, corners="each", corner_each=tuple(v * em for v in sizes)) if sizes \
            else look
        outline = style.draw_card(p, rect, 22 * scale, drawn, card=card)
        if bar_w:
            p.save()
            p.setClipPath(outline)
            p.fillRect(QRectF(rect.left(), rect.top(), bar_w, rect.height()), style.qcolor(style.colour(
                settings.get("bar_color")) or look.accent))
            p.restore()
    shadow = bool(settings.get("text_shadow", False))
    space = metrics.horizontalAdvance(" ")
    top = rect.top() + (box_h - line_h * len(shown)) / 2
    inner_left, inner_w = rect.left() + bar_w, rect.width() - bar_w
    k = 0
    for line in shown:
        count = len(line.split())
        line_words = coloured[k:k + count]
        k += count
        width = metrics.horizontalAdvance(line)
        left = {"l": inner_left + pad, "r": inner_left + inner_w - pad - width}.get(
            across, inner_left + (inner_w - width) / 2)
        base = top + metrics.ascent()
        path_all = QPainterPath()
        pieces = []
        cursor = left
        for word, colour in line_words:
            path = QPainterPath()
            path.addText(QPointF(cursor, base), font, word)
            pieces.append((path, colour))
            path_all.addPath(path)
            cursor += metrics.horizontalAdvance(word) + space
        if shadow:
            for offset, alpha in ((0.08, 120), (0.05, 90)):
                p.fillPath(path_all.translated(0, font_px * offset), QColor(0, 0, 0, alpha))
        if stroke > 0:
            p.strokePath(path_all, QPen(QColor(0, 0, 0), stroke * 2, Qt.PenStyle.SolidLine,
                                        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        for path, colour in pieces:
            p.fillPath(path, QBrush(style.qcolor(style.colour(colour) or colour)))
        top += line_h
    p.end()
    return image


# The source --------------------------------------------------------------------------------------------------------

def _in_use() -> bool:
    """Someone can see the captions: you're live or recording, or an app (Zoom, Discord...) is watching SprigCast
    Camera (Dew: captions stopping mid-call). Clips kept ready don't count, or captions would never rest for those
    who keep them ready all the time: a clip saved while resting has no captions."""
    from sprigcast.plugin_hooks import output_since

    if output_since("stream") is not None or output_since("record") is not None:
        return True
    try:
        from sprigcast.output import virtualcam

        return bool(virtualcam.WATCHED[0])
    except Exception:  # noqa: BLE001 (no camera part in this build)
        return False


@register(KIND)
class LiveCaptionsSource(Source):
    label = "Live Captions"
    defaults = {"listen_to": "", "language": "en", "speech_model": "tiny", "lines": 2, "words_per_line": 7, "place": "bc", "all_caps": False,
                "hide_after": 4.0, "save_srt": True, "player_cc": True, "words_to_know": "SprigCast, SlothBloom",
                "on_screen": True,
                "caption_style": "leaf", "text_color": "#f2f7f3", "word_color": "#4fd88f", "word_on": True,
                "word_fill": False, "card_color": "#151c19", "box_opacity": 85, "text_outline": 0,
                "text_shadow": False, "font_weight": 900, "corner_sizes": "", "bar_color": "",
                "accent_color": "#4fd88f", "font": "", "text_scale": 100, "text_scale_tall": 160, "corners": "leaf",
                "custom_look": ""}
    choices = {
        "listen_to": _sounds,
        "language": LANGUAGES,
        "speech_model": MODEL_SIZES,
        "lines": ((1, "1"), (2, "2"), (3, "3")),
        "place": PLACES,
        "caption_style": tuple(STYLE_NAMES.items()),
        "font_weight": ((400, "Regular"), (700, "Bold"), (800, "Extra Bold"), (900, "Black")),
    }
    ranges = {"words_per_line": (0, 12, 1, ""), "box_opacity": (0, 100, 5, "%"), "text_outline": (0, 8, 1, "px"),
              "text_scale_tall": (50, 250, 5, "%"),
              "hide_after": (1.0, 15.0, 0.5, "s")}  # (user 2026-12-24) decimal sliders
    looks = {STYLE_NAMES[k]: v for k, v in sorted(CAPTION_STYLES.items(), key=lambda kv: STYLE_NAMES[kv[0]])}
    # (user 2026-12-05 "all plugins need a v1 makeover") titled cards on Settings, units beside the boxes
    cards = (
        ("Listening", ("listen_to", "language")),
        ("On Screen", ("lines", "words_per_line", "place", "all_caps", "hide_after")),
        ("Closed Captions", ("player_cc", "save_srt")),
    )
    card_switches = {"On Screen": "on_screen"}
    labels = {"listen_to": "Listen To", "words_to_know": "Words to Know", "on_screen": "Show Captions"}
    # (user 2026-12-22, Petal's step pages) numbered steps
    # (user 2026-12-27 "Looks good" on Petal's plugins12) Quick Start holds what you set first; the rest is under More
    steps = (("Quick Start", ("listen_to", "language")),
             ("The Captions", ("on_screen", "lines", "words_per_line", "place", "all_caps", "hide_after",
                               "text_scale_tall")),
             ("Pick a Look", ("text_color", "word_on", "word_color", "word_fill", "card_color", "box_opacity",
                              "font_weight", "text_outline", "text_shadow", "bar_color")))
    look_panel = "The Words"  # (under the look tiles)
    advanced_keys = ("font_weight", "text_outline", "text_shadow", "box_opacity", "word_color", "bar_color")
    units = {"hide_after": "s"}
    number_only = ("words_per_line",)
    off_at_zero = {"words_per_line": ("Limit Words per Line", 7)}
    preview = True  # the pop-up shows a sample line in the chosen look, with no listening
    sleeps = True  # off air it stops listening; a minute later the helper ends too
    sharp = True  # drawn at the size it's shown
    own_sprig = (W, H)
    own_sprig_corner = "bottom_center"
    tall_twin = (TALL_W, TALL_H)  # on a vertical canvas: a twin source following this one, shaped for it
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
        self._too_slow = False  # Sharper fell behind on this PC: Light until the setting changes again
        self._slow_lines = 0
        self._srt: SrtWriter | None = None
        self._srt_session = None
        self._hidden = False
        self._cc_on = False  # this one told cc608 the stream carries closed captions
        self._rested = False  # stopped listening: on screen, but neither live nor recording for REST_AFTER_S
        self._idle_since = time.monotonic()
        self._rest_look = 0.0
        self.status = "ok"

    @property
    def follows(self) -> str:
        """The captions this one is the vertical twin of ("" for captions of their own)."""
        return str(self.settings.get("follows") or "")

    @property
    def size(self) -> tuple[int, int]:
        return (TALL_W, TALL_H) if self.follows else (W, H)

    # On air only -----------------------------------------------------------------------------------------------

    tile_hides = ("corner_sizes",)  # V1's look tiles set it; no row of its own (app/look_tiles.py)

    @classmethod
    def tile_sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """Two words on one line for a look's tile in V1's Style page (app/look_tiles.py)."""
        return paint("Hello", {**cls.defaults, **settings, "lines": 1, "words_per_line": 0}, detail, "garden")

    @classmethod
    def sample(cls, settings: dict[str, Any], detail: float = 1.0):
        """A sample line in these settings' look (the pop-up's Preview, V1's tiles): nothing is listened to."""
        return paint(SAMPLE_SAID, {**cls.defaults, **settings}, detail, SAMPLE_HEARING)

    @property
    def _draft(self) -> bool:
        """The pop-up's preview, or a vertical twin: neither listens (a twin shows its leader's words)."""
        return self.id == DRAFT_ID or bool(self.follows)

    def start(self) -> None:
        if not self._draft:
            _LEADERS[self.id] = self
            self._listen()

    def wake(self) -> None:
        self._card.forget()
        self._rested, self._idle_since = False, time.monotonic()  # shown again: another few minutes to try it
        if not self._hidden and not self._draft:
            self._listen()

    def sleep(self) -> None:
        self._quiet()
        self._frame.release()

    def set_hidden(self, hidden: bool) -> None:
        self._hidden = hidden
        if hidden:
            self._quiet()
        elif not self._draft:
            self._rested, self._idle_since = False, time.monotonic()
            self._listen()

    def stop(self) -> None:
        if _LEADERS.get(self.id) is self:
            del _LEADERS[self.id]
        with self._lock:
            self._dead = True
        self._quiet()
        self._want.set()  # wakes a parked thread so it sees it's done
        with self._lock:
            worker = self._worker
        if worker is None:
            self._drop_helper()

    def update(self, settings: dict[str, Any]) -> None:
        keys = ("listen_to", "language", "speech_model", "words_to_know")
        before = {k: self.settings.get(k) for k in keys}
        super().update(settings)
        self._card.forget()
        if {k: settings.get(k) for k in keys} != before and self._want.is_set() and not self._draft:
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
        size = str(self.settings.get("speech_model", "tiny") or "tiny")
        if size != "base":
            self._too_slow = False
        which = model_for(language, "tiny" if self._too_slow else size)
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
        log.info("captions: %s ready in %d ms, %s model (%s)", self.id, helper.load_ms, which,
                 helper.system.strip()[:120])
        self._helper, self._helper_key = helper, key
        return helper

    def _listening_words(self) -> str:
        return "Listening (Light: Sharper too slow here)" if self._too_slow else "Listening"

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

    def _log_heard(self, heard: dict, segmenter: "Segmenter", final: bool = False) -> dict:
        """(user 2026-12-25 "check logs") once a minute, and when captions stop, one line about what was heard
        and why anything was left out, so a missed sentence can be traced in the log. Quiet minutes write nothing."""
        now = time.monotonic()
        if not final and now - heard["since"] < LOG_EVERY:
            return heard
        lost = self.ear.dropped - heard["lost_from"]
        short = segmenter.too_short - heard["short_from"]
        if heard["lines"] or lost or short or heard["doubted"]:
            floor_db = 20 * np.log10(max(segmenter.floor, 1e-6))
            line_db = 20 * np.log10(segmenter.threshold())
            log.info("captions: %d lines, %d shown; left out: %d as not speech%s, %d only the known words, "
                     "%d too short; room noise %.0f dBFS, voice from %.0f dBFS; slowest %d ms; sound lost: %d blocks",
                     heard["lines"], heard["shown"], heard["doubted"],
                     f" (last: {heard['last_doubted']})" if heard["last_doubted"] else "", heard["prompt"], short,
                     floor_db, line_db, heard["slowest"], lost)
        heard.update(_heard())  # in place: _run's own copy writes the last line when captions stop
        heard["lost_from"], heard["short_from"] = self.ear.dropped, segmenter.too_short
        return heard

    def _wait_for_a_voice(self, stop: threading.Event, segmenter: "Segmenter") -> list[tuple[str, np.ndarray]]:
        """Off air, the speech model is loaded once somebody talks, not before: it took 602 MB on the PC with nobody
        speaking (Dew, 0.7 build 4). segmenter hears the wait too, so the first words are there once it's loaded.
        Returns any line that already ended."""
        language = str(self.settings.get("language", "en") or "en")
        size = str(self.settings.get("speech_model", "tiny") or "tiny")
        if (self._helper is not None or helper_path() is None
                or not model_ready(model_for(language, "tiny" if self._too_slow else size))):
            return []  # (not downloaded yet: fetched now, as the store says, not in the middle of a sentence)
        self.status = self._listening_words()
        while not (stop.is_set() or segmenter.speaking or _in_use()):
            self.ear.ready.wait(0.25)
            self.ear.ready.clear()
            block = self.ear.take()
            lines = [e for e in segmenter.feed(to_speech_rate(block)) if e[0] == "final"] if block is not None else []
            if lines:
                return lines
        return []

    def _run(self, stop: threading.Event) -> None:
        segmenter = Segmenter()
        try:
            early = self._wait_for_a_voice(stop, segmenter)
            if stop.is_set():
                return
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
        heard = _heard()
        heard["lost_from"], heard["short_from"] = self.ear.dropped, segmenter.too_short
        log.info("captions: %s listening to %s (%s model, %s)", self.id, self.settings.get("listen_to") or "the mic",
                 self.settings.get("speech_model") or "tiny", self.settings.get("language") or "en")
        try:
            self._hear(stop, helper, segmenter, heard, early)
        finally:
            self._log_heard(heard, segmenter, final=True)

    def _hear(self, stop: threading.Event, helper, segmenter: "Segmenter", heard: dict, early=()) -> None:
        keeps_up = True
        self.status = self._listening_words()
        if self.settings.get("player_cc", True):
            from sprigcast.output import cc608

            self._cc_on = True
            cc608.wanted(True)
        while not stop.is_set():
            self.ear.ready.wait(0.25)
            self.ear.ready.clear()
            heard = self._log_heard(heard, segmenter)
            if self.settings.get("player_cc", True):
                from sprigcast.output import cc608

                cc608.clear(float(self.settings.get("hide_after", 4.0) or 4.0))
            if stop.is_set():
                break
            block = self.ear.take()
            events, early = list(early), ()  # (said while the speech model waited to be loaded)
            if block is not None:
                events += segmenter.feed(to_speech_rate(block))
            elif self.ear.muted and segmenter.talking:
                events += segmenter.flush()  # muted mid-sentence: what was said so far, then nothing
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
                if final and self._helper_key and str(self._helper_key[1]).startswith("base-"):
                    self._slow_lines = self._slow_lines + 1 if ms > seconds * 1000 * TOO_SLOW else 0
                    if self._slow_lines >= TOO_SLOW_TIMES:
                        log.info("captions: Sharper took %d ms for %.1f s of speech; back to Light", ms, seconds)
                        self._too_slow, self._slow_lines = True, 0
                        try:
                            helper = self._get_helper(stop)
                        except Exception:  # noqa: BLE001
                            return
                        if helper is None:
                            return
                if doubted(text, no_speech):
                    if final and text.strip():
                        heard["doubted"] += 1
                        heard["last_doubted"] = f"{text.strip()[:40]} ({no_speech:.2f})"
                    text = ""
                known = known_words(self.settings.get("words_to_know", ""))
                if known and only_the_prompt(text, known):
                    heard["prompt"] += final
                    text = ""
                if final:
                    heard["lines"] += 1
                    heard["shown"] += bool(text.strip())
                    heard["slowest"] = max(heard["slowest"], ms)
                text = fix_words(text, known)
                if stop.is_set():
                    break
                shown = self.board.say(text, final, time.monotonic(),
                                       float(self.settings.get("hide_after", 4.0) or 0.0))
                self.status = self._listening_words()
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

    def rest_look(self, now: float) -> None:
        """Once a second while drawn: on screen but neither live nor recording for REST_AFTER_S, it stops listening,
        so the helper ends and its speech model's memory goes back (Dew, 0.7 build 3: the helper ran on an hour
        after the stream, Ending Soon still on screen, 662 MB set aside). Going live, recording or an app watching
        SprigCast Camera starts it again (_in_use)."""
        if self._draft or now - self._rest_look < 1.0:
            return
        self._rest_look = now
        if _in_use():
            self._idle_since = now
            if self._rested:
                self._rested = False
                if not self._hidden:
                    log.info("captions: %s listening again", self.id)
                    self._listen()
            return
        if not self._rested and now - self._idle_since >= REST_AFTER_S:
            self._rested = True
            log.info("captions: %s resting (%.0f min not live, recording or on SprigCast Camera)", self.id,
                     REST_AFTER_S / 60)
            self._quiet()
            self.status = RESTING

    def video_frame(self) -> np.ndarray | None:
        self.rest_look(time.monotonic())
        settings = self.settings
        if self.follows:  # a vertical twin: its leader's words, in its leader's look, shaped for a tall canvas
            leader = _LEADERS.get(self.follows)
            settings = {**(leader.settings if leader is not None else self.defaults), "_tall": True}
            board = leader.board if leader is not None else None
        else:
            board = self.board
        if self.id == DRAFT_ID:  # the pop-up's Preview: a sample line, nothing listened to
            said, hearing = SAMPLE_SAID, SAMPLE_HEARING
        elif board is not None and settings.get("on_screen", True):
            said, hearing = board.parts(time.monotonic(), float(settings.get("hide_after", 4.0) or 0.0))
        else:
            said, hearing = "", ""
        key = (said, hearing, self.detail, tuple(sorted((k, str(v)) for k, v in settings.items())))
        frame = self._card.picture(key, paint, said, dict(settings), self.detail, hearing,
                                   BACKDROP if self.id == DRAFT_ID else "")
        if not said and not hearing and isinstance(frame, np.ndarray) and frame.ndim == 3 \
                and not isinstance(frame, Clear) and not frame[..., 3].any():
            # Nothing said yet and nothing drawn: marked clear (same size, nothing moves), so Build shows the
            # sample where the captions sit (Dew's app sweep, 12-08: the canvas showed nothing).
            frame = frame.view(Clear)
        return frame


# Right-click > Preview (user 2026-12-22): this plugin's own moments ---------------------------------------------


def _moment(settings, moment, _gone, detail, _size):
    """What's said is made up: nothing is listened to."""
    said = SAMPLE_SAID if moment == "one" else f"{SAMPLE_SAID} and then we all climbed back up to the very top branch"
    tall = {"_tall": True} if settings.get("follows") else {}
    return paint(said, {**settings, **tall}, detail, SAMPLE_HEARING)


moments.add(LiveCaptionsSource, (("one", "You're Talking"), ("long", "Talking for a While")), _moment)
