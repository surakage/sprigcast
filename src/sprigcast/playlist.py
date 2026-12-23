"""Playlists: one sound file leaf that plays several files in turn (user 2026-12-19, "Go ahead" on OBS's VLC-style
playlist with shuffle: Starting Soon music that isn't one track looping).

A sound file's settings may hold `playlist`, the files in order. The leaf's `path` is the one playing now, so the
player itself never changes: when it ends, the next file becomes its path and plays (MainWindow's playlist look,
app/playlists.py). `shuffle` plays them in a mixed order, a new one each time round; `loop_list` (on) starts the list
again after the last, off it stops there. A file's own loop is off while a list plays, or the first file would
never end. `playlist_folder` instead plays every sound file in one folder, A-Z (files added later join).
Next and Previous step through it (media.next / media.previous, hotkeys media:<id>:next / :previous).

Light: nothing runs for a leaf without a list; with one, a look twice a second at what its player already says.
"""

from __future__ import annotations

import logging
import random
from typing import Any

CROSSFADE_MAX_S = 12.0  # (user 2026-12-20 via Maple) `crossfade_s`: seconds the next track fades in over this one
log = logging.getLogger(__name__)

PREVIOUS_RESTARTS_S = 3.0  # Previous this far into a file starts it over, as music players do; sooner, the one before


FOLDER = "playlist_folder"  # (user 2026-12-19 "play from a folder as well along with adding tracks")
FOLDER_LOOK_S = 5.0  # a folder's change time is looked at no more often than this (the list look runs 2/s)
_folders: dict[str, tuple[float, int, list[str]]] = {}  # folder -> (looked at, its change time, sound files A-Z)


def folder(settings: dict[str, Any] | None) -> str:
    """The folder a playlist plays from, or "" for a list of picked files."""
    return str((settings or {}).get(FOLDER) or "").strip()


def folder_files(path: str, fresh: bool = False) -> list[str]:
    """Every sound file right in this folder, A-Z by name. The window's thread asks twice a second, so the folder is
    looked at (one stat) at most every FOLDER_LOOK_S and read again only when it changed (a file added, removed or
    renamed): a cold disk or network folder can't hold the window. fresh: look now (a folder just picked)."""
    import time
    from pathlib import Path

    from sprigcast.sources.media import AUDIO_EXTS

    now = time.monotonic()
    kept = _folders.get(path)
    if kept is not None and not fresh and now - kept[0] < FOLDER_LOOK_S:
        return kept[2]
    where = Path(path)
    try:
        changed = where.stat().st_mtime_ns
    except OSError:
        _folders[path] = (now, 0, [])
        return []
    if kept is not None and kept[1] == changed:
        _folders[path] = (now, changed, kept[2])
        return kept[2]
    try:
        files = sorted((str(f) for f in where.iterdir() if f.suffix.lower() in AUDIO_EXTS and f.is_file()),
                       key=lambda f: Path(f).name.lower())
    except OSError:
        files = []
    _folders[path] = (now, changed, files)
    return files


def tracks(settings: dict[str, Any] | None) -> list[str]:
    """The playlist's files, in order (blanks and repeats of one file left out). Fewer than two: no playlist. A
    playlist from a folder is that folder's sound files now, A-Z, so files put in it later join on their own."""
    if folder(settings):
        return folder_files(folder(settings))
    names = (settings or {}).get("playlist")
    if not isinstance(names, (list, tuple)):
        return []
    from sprigcast.sources.media import is_sound_file

    out: list[str] = []
    seen: set[str] = set()  # (Mike export 2026-12-19-2305) a set: "not in out" made a big list's every look slow
    for name in names:
        name = str(name or "").strip()
        if name and name not in seen:
            seen.add(name)
            if not is_sound_file(name):  # (Dew, 0.7 build 3) a video typed in stopped the list on it for good
                _left_out(name)
                continue
            out.append(name)
    return out


_SAID_LEFT_OUT: set[str] = set()


def _left_out(name: str) -> None:
    """Said once a file: only sound files play in a playlist (no file names in the log)."""
    if name not in _SAID_LEFT_OUT:
        _SAID_LEFT_OUT.add(name)
        from pathlib import Path

        log.info("playlist: a %s file was left out (a playlist plays sound files only)",
                 Path(name).suffix.lower() or "file without a type")


def crossfade_seconds(settings: dict[str, Any] | None) -> float:
    """The list's crossfade (0 = off: one track ends, then the next starts, each with its own fade in and out)."""
    try:
        value = float((settings or {}).get("crossfade_s") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return min(max(value, 0.0), CROSSFADE_MAX_S)


def is_playlist(settings: dict[str, Any] | None) -> bool:
    return len(tracks(settings)) >= 2


def loops(settings: dict[str, Any] | None) -> bool:
    return bool((settings or {}).get("loop_list", True))


class Order:
    """The order one leaf's list plays in: as listed, or shuffled (a new mix each time round, never starting with the
    one that just ended, so a song doesn't play twice in a row)."""

    def __init__(self, rng: random.Random | None = None):
        self._rng = rng or random.Random()
        self._order: list[str] = []
        self._made_for: tuple = ()

    def order(self, settings: dict[str, Any]) -> list[str]:
        files = tracks(settings)
        key = (tuple(files), bool(settings.get("shuffle")))
        if key != self._made_for or sorted(self._order) != sorted(files):
            self._made_for = key
            self._order = self._mixed(files, None) if settings.get("shuffle") else list(files)
        return self._order

    def _mixed(self, files: list[str], last: str | None) -> list[str]:
        mixed = list(files)
        self._rng.shuffle(mixed)
        if last is not None and len(mixed) > 1 and mixed[0] == last:
            mixed.append(mixed.pop(0))
        return mixed

    def step(self, settings: dict[str, Any], current: str, step: int) -> str | None:
        """The file after (step 1) or before (step -1) the one playing. None: the list ended and doesn't loop (or
        Previous on the first one without a loop)."""
        nxt, mix = self.peek(settings, current, step)
        self.take(mix)
        return nxt

    def peek(self, settings: dict[str, Any], current: str, step: int) -> tuple[str | None, list[str] | None]:
        """step() without moving on: the file, and the new mix a shuffled round would start (None: the same mix).
        take(mix) once that file really plays. A Crossfade asked every half second near a track's end and refused
        (a video) mixed the round again each time, so tracks were skipped or played twice (Dew, 0.7 deep dive)."""
        order = self.order(settings)
        if not order:
            return None, None
        at = order.index(current) if current in order else -1
        nxt = at + step
        if 0 <= nxt < len(order):
            return order[nxt], None
        if not loops(settings):
            return None, None
        if step > 0 and settings.get("shuffle"):  # round again: a new mix
            mix = self._mixed(order, current)
            return mix[0], mix
        return order[nxt % len(order)], None

    def take(self, mix: list[str] | None) -> None:
        if mix is not None:
            self._order = mix


def label(settings: dict[str, Any] | None, current: str) -> str:
    """ "Song name (2 of 5)" for the Now Playing line, by the file's name without its folder or extension."""
    files = tracks(settings)
    from pathlib import Path

    name = Path(str(current or "")).stem or "No file"
    if current in files:
        return f"{name} ({files.index(current) + 1} of {len(files)})"
    return name
