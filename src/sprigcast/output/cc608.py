"""Closed captions inside the stream: CEA-608 roll-up captions, the kind the YouTube and Facebook players show
under their CC button (Twitch to be checked on a hidden test stream).

Live captions (store/live_captions.py) hands each finished line to :func:`say`; every writer open now (streams and
recordings written by the engine, output/recorder.py) gets the line as CEA-608 byte pairs, which the engine's writer
puts in the video one pair a picture as A/53 caption data (native/core writer.cpp sc_writer_captions). x264, NVENC
and Quick Sync carry them; an encoder without caption support leaves them out. Nothing runs while nobody speaks.

Roll-up, two rows at the bottom (RU2): each line is a carriage return and its characters, so the player scrolls the
last two lines. Control codes go twice (608's redundancy); every byte has odd parity. :func:`clear` blanks the
captions after a quiet spell.

Sooner (V1 build 8: the CC line ran about 2.5 s behind the card): 608 carries about 60 characters a second, so a whole
line sent only once it's finished queues up behind itself. The words go out as they settle instead (:func:`hearing`:
a word two partial hearings agree on, never the newest one, which may still change), and :func:`say` sends what's
left once the line is finished. A line's place and roll-up codes go once, at its start; a row that fills inside the
line costs only a carriage return.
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


def _text(chars: str) -> bytes:
    data = chars.encode("ascii", "replace")
    if len(data) % 2:
        data += b"\x00"  # a null: drawn as nothing
    return bytes(odd(b) for b in data)


def words_pairs(words: list[str], column: int = -1, width: int = ROW_CHARS) -> tuple[bytes, int]:
    """The pairs that put `words` on screen, going on from `column` characters into the bottom row (-1: a new line,
    so the rows roll up first). Returns (pairs, the column after them)."""
    out = bytearray()
    chars = ""
    for word in words:
        word = word[:width]
        if not word:
            continue
        if column < 0 or column + 1 + len(word) > width:
            out += _text(chars)
            chars = ""
            # A new line: roll-up, the rows go up, the bottom row from its left edge. A full row inside a line:
            # just the carriage return (the cursor goes to the bottom row's left edge on its own).
            out += (_control(RU2) + _control(CR) + _control(PAC_ROW15)) if column < 0 else _control(CR)
            chars, column = word, len(word)
        else:
            chars += " " + word
            column += 1 + len(word)
    out += _text(chars)
    return bytes(out), column


def line_pairs(text: str) -> bytes:
    """The byte pairs that roll `text` up onto the screen as a line of its own."""
    return words_pairs(plain(text).split(" "))[0]


def clear_pairs() -> bytes:
    return _control(EDM)


# The writers open now --------------------------------------------------------------------------------------------

_writers: "weakref.WeakSet" = weakref.WeakSet()
_lock = threading.Lock()
_said_at = 0.0
_shown = False
_refused_logged = False
# The line being said: its words already sent, the last hearing's words, and the bottom row's column (-1: none yet).
_sent: list[str] = []
_heard: list[str] = []
_column = -1
_strayed = False  # a hearing went another way than the words already sent: the rest waits for the finished line


_wanted = False


def wanted(on: bool) -> None:
    """Live captions is listening with the CC button on (True) or stopped (False). While on, every writer gets a
    blank-the-captions code at once, so players and ffprobe see from the first seconds that the video has closed
    captions (V1 build 8: ffprobe didn't list them, as the first line came long after its look at the start)."""
    global _wanted
    with _lock:
        was, _wanted = _wanted, on
    if on and not was:
        _send(clear_pairs())


def attach(writer) -> None:
    """A writer (sprigcore.Writer) that should carry captions from now on. Kept weakly: a closed one just goes."""
    with _lock:
        _writers.add(writer)
        announce = _wanted
    if announce:
        try:
            writer.captions(clear_pairs())
        except Exception:  # noqa: BLE001 (an engine without captions)
            detach(writer)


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


def _key(word: str) -> str:
    return "".join(ch for ch in word.lower() if ch.isalnum())


def _send_words(words: list[str], new_line: bool) -> int:
    global _said_at, _shown, _column
    pairs, _column = words_pairs(words, -1 if new_line else _column)
    if not pairs:
        return 0
    _said_at, _shown = time.monotonic(), True
    return _send(pairs)


def hearing(text: str) -> int:
    """What's being said so far (a partial hearing): the words this one and the last one agree on go out now, all but
    the newest (it may be cut off mid-word). Returns how many writers took them (0 when nothing new settled)."""
    global _heard, _sent, _strayed
    words = [w for w in plain(text).split(" ") if w]
    before, _heard = _heard, words
    if _strayed:
        return 0
    settled = 0
    for a, b in zip(before, words[:-1]):
        if _key(a) != _key(b):
            break
        settled += 1
    if settled <= len(_sent):
        return 0
    if [_key(w) for w in words[:len(_sent)]] != [_key(w) for w in _sent]:
        _strayed = True
        return 0
    new = words[len(_sent):settled]
    first = not _sent
    _sent = _sent + new
    return _send_words(new, first)


def say(text: str) -> int:
    """A finished line of captions into every writer open now: the words not sent yet while it was heard (all of
    them when none were). Returns how many writers took it."""
    global _sent, _heard, _strayed
    words = [w for w in plain(text).split(" ") if w]
    sent = _sent
    _sent, _heard, _strayed = [], [], False
    if not words:
        return 0
    if not sent:
        return _send_words(words, True)
    # Words already on screen can't come back: the finished line goes on from where they end (a word heard
    # differently at the end is shown as finally heard from that place on).
    rest = words[len(sent):]
    return _send_words(rest, False) if rest else 0


def clear(after: float) -> bool:
    """Blank the captions once nothing was said for `after` seconds (once per quiet spell)."""
    global _shown, _column
    if not _shown or time.monotonic() - _said_at < after:
        return False
    _shown, _column = False, -1
    _send(clear_pairs())
    return True
