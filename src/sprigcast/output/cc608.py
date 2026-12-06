"""Closed captions inside the stream: CEA-608 roll-up captions, the kind the YouTube and Facebook players show
under their CC button (Twitch to be checked on a hidden test stream).

Live captions (store/live_captions.py) hands each finished line to :func:`say`; every writer open now (streams and
recordings written by the engine, output/recorder.py) gets the line as CEA-608 byte pairs, which the engine's writer
puts in the video one pair a picture as A/53 caption data (native/core writer.cpp sc_writer_captions). x264, NVENC
and Quick Sync carry them; an encoder without caption support leaves them out. Nothing runs while nobody speaks.

Roll-up, two rows at the bottom (RU2): each line is a carriage return and its characters, so the player scrolls the
last two lines. Control codes go twice (608's redundancy); every byte has odd parity. :func:`clear` blanks the
captions after a quiet spell.
"""

from __future__ import annotations

import logging
import threading
import time
import weakref

log = logging.getLogger(__name__)

ROW_CHARS = 32  # a 608 row
# Channel 1 (field 1) control codes.
RU2 = (0x14, 0x25)  # roll-up, two rows
CR = (0x14, 0x2D)  # carriage return: the rows roll up, a new empty one at the bottom
EDM = (0x14, 0x2C)  # erase displayed memory
PAC_ROW15 = (0x14, 0x60)  # the bottom row, white, from the left edge
# Characters 608 draws differently from ASCII (its own accented letters at these codes): sent as near ones.
SWAP = {"*": "x", "\\": "/", "^": "'", "_": "-", "`": "'", "{": "(", "}": ")", "|": "/", "~": "-",
        "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...", "–": "-", "—": "-"}


def odd(byte: int) -> int:
    """The byte with 608's odd parity in its top bit."""
    byte &= 0x7F
    return byte | (0x80 if bin(byte).count("1") % 2 == 0 else 0)


def _control(code: tuple[int, int]) -> bytes:
    pair = bytes((odd(code[0]), odd(code[1])))
    return pair + pair  # sent twice: a decoder that misses one still acts once


def plain(text: str) -> str:
    """Text 608's basic characters can show: accents dropped where there's a plain letter, others left out."""
    import unicodedata

    out = []
    for ch in " ".join(text.split()):
        ch = SWAP.get(ch, ch)
        if len(ch) == 1 and not 0x20 <= ord(ch) < 0x7F:
            ch = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
        out.append(ch)
    return "".join(out)


def rows(text: str, width: int = ROW_CHARS) -> list[str]:
    """Words wrapped into 608 rows (a word longer than a row is cut)."""
    lines: list[str] = []
    line = ""
    for word in plain(text).split(" "):
        if not word:
            continue
        word = word[:width]
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        lines.append(line)
    return lines


def line_pairs(text: str) -> bytes:
    """The byte pairs that roll `text` up onto the screen: RU2, then for each row a CR, the row's place and its
    characters (two a pair, the last padded)."""
    out = bytearray()
    for row in rows(text):
        out += _control(RU2) + _control(CR) + _control(PAC_ROW15)
        data = row.encode("ascii", "replace")
        if len(data) % 2:
            data += b"\x00"
        out += bytes(odd(b) for b in data)
    return bytes(out)


def clear_pairs() -> bytes:
    return _control(EDM)


# The writers open now --------------------------------------------------------------------------------------------

_writers: "weakref.WeakSet" = weakref.WeakSet()
_lock = threading.Lock()
_said_at = 0.0
_shown = False
_refused_logged = False


def attach(writer) -> None:
    """A writer (sprigcore.Writer) that should carry captions from now on. Kept weakly: a closed one just goes."""
    with _lock:
        _writers.add(writer)


def detach(writer) -> None:
    with _lock:
        _writers.discard(writer)


def _send(pairs: bytes) -> int:
    global _refused_logged
    with _lock:
        writers = list(_writers)
    sent = 0
    for writer in writers:
        try:
            if writer.captions(pairs):
                sent += 1
            elif not _refused_logged:
                _refused_logged = True
                log.info("captions: a writer had too many captions waiting; this line was left out of it")
        except Exception:  # noqa: BLE001 (closed meanwhile, or an engine without captions: nothing to do)
            detach(writer)
    return sent


def say(text: str) -> int:
    """A finished line of captions into every writer open now. Returns how many took it."""
    global _said_at, _shown
    pairs = line_pairs(text)
    if not pairs:
        return 0
    _said_at, _shown = time.monotonic(), True
    return _send(pairs)


def clear(after: float) -> bool:
    """Blank the captions once nothing was said for `after` seconds (once per quiet spell)."""
    global _shown
    if not _shown or time.monotonic() - _said_at < after:
        return False
    _shown = False
    _send(clear_pairs())
    return True
