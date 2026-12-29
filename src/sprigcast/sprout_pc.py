"""What Sprouts do with this PC: a line from a text file or one more in it, a notification, a key press, a program
opened, and which programs are open now. A file, a key and a program are only ever what the streamer wrote in the step:
nothing a viewer typed goes into them (their words can go in the line that's added)."""

from __future__ import annotations

import logging
import os
import random
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from sprigcast.chat_actions import ActionError

log = logging.getLogger(__name__)

TEXT_FILES = (".txt", ".csv", ".log", ".md")
LARGEST = 5_000_000  # bytes: a list of lines, never a whole log of a game
LOOK_S = 5.0  # how often the open programs are looked at, while a Sprout waits for one
_FILES = threading.Lock()


def _text_file(path: str) -> Path:
    file = Path(path.strip().strip('"')).expanduser()
    if not path.strip():
        raise ActionError("it has no file picked")
    if file.suffix.lower() not in TEXT_FILES:
        raise ActionError("it can only use a text file (.txt, .csv, .log or .md)")
    if not file.is_absolute():
        raise ActionError("the file needs its whole path")
    return file


def read_line(path: str, which: str, number: int = 1) -> str:
    """A line of a text file: "random", "first", "last" or "number". Empty lines don't count."""
    file = _text_file(path)
    try:
        if file.stat().st_size > LARGEST:
            raise ActionError("that file is too big")
        with _FILES:
            text = file.read_text("utf-8-sig", errors="replace")
    except OSError:
        raise ActionError(f"it can't read {file.name}") from None
    lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    if which == "random":
        return random.choice(lines)
    if which == "number":
        return lines[number - 1] if number <= len(lines) else ""
    return lines[-1 if which == "last" else 0]


def add_line(path: str, words: str) -> None:
    file = _text_file(path)
    try:
        with _FILES:
            if file.exists() and file.stat().st_size > LARGEST:
                raise ActionError("that file is too big")
            before = file.read_bytes()[-1:] if file.exists() else b""
            with file.open("a", encoding="utf-8", newline="\n") as out:
                out.write(("\n" if before not in (b"", b"\n") else "") + " ".join(words.split()) + "\n")
    except OSError:
        raise ActionError(f"it can't write to {file.name}") from None


def press(combo: str, used: set[str]) -> None:
    """Press a key, or keys together ("Ctrl+Shift+F5"), for the program in front. used: SprigCast's own hotkeys,
    which would set off more of its own things."""
    from sprigcast.app.hotkeys import to_pynput

    plain = combo.replace(" ", "").lower()
    if not plain:
        raise ActionError("it has no key picked")
    if plain in {u.replace(" ", "").lower() for u in used}:
        raise ActionError("that key is one of SprigCast's own hotkeys")
    asked = to_pynput(combo)
    if not asked:
        raise ActionError(f"it can't press {combo}")
    try:
        from pynput import keyboard

        keys = keyboard.HotKey.parse(asked)
        board = keyboard.Controller()
    except Exception:  # noqa: BLE001 (no keyboard to press here: Wayland, a Mac that hasn't allowed it)
        raise ActionError("this PC doesn't let SprigCast press keys") from None
    down = []
    try:
        for key in keys:
            board.press(key)
            down.append(key)
        time.sleep(0.05)  # a game reads its keys once a frame
    finally:
        for key in reversed(down):
            board.release(key)


def open_program(path: str) -> None:
    file = Path(path.strip().strip('"')).expanduser()
    if not path.strip():
        raise ActionError("it has no program picked")
    if not file.is_absolute() or not file.exists():
        raise ActionError(f"{file.name or 'that program'} isn't there")
    try:
        if sys.platform == "win32":
            os.startfile(str(file))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(file)])
        else:
            subprocess.Popen([str(file)], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        raise ActionError(f"it can't open {file.name}") from None


def notify(words: str) -> None:
    """A notification on this PC, never on stream. The window's thread."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    windows = app.topLevelWidgets() if isinstance(app, QApplication) else []
    icon = next((i for w in windows if (i := getattr(getattr(w, "tray", None), "icon", None)) is not None), None)
    if icon is None or not icon.isVisible():
        raise ActionError("notifications need SprigCast's icon by the clock")
    icon.showMessage("SprigCast", words)


def plain_name(program: str) -> str:
    """"C:\\Games\\Celeste.exe" and "celeste" are the same program."""
    name = re.split(r"[\\/]", program.strip().strip('"'))[-1].lower()
    return name[:-4] if name.endswith((".exe", ".app")) else name


class Programs:
    """Which programs opened or closed since the last look, looked at off the window's thread."""

    def __init__(self) -> None:
        self.open: set[str] | None = None
        self.next = 0.0
        self.busy = False
        self.found: set[str] | None = None

    def forget(self) -> None:
        self.open = self.found = None
        self.next = 0.0

    def look(self, now: float, tell: Callable[[str, str], None]) -> None:
        """Once a second or so: tell("opens" or "closes", name) for what changed."""
        found, self.found = self.found, None
        if found is not None:
            before, self.open = self.open, found
            if before is not None:
                for name in sorted(found - before):
                    tell("opens", name)
                for name in sorted(before - found):
                    tell("closes", name)
        if self.busy or now < self.next:
            return
        self.busy, self.next = True, now + LOOK_S
        threading.Thread(target=self._read, name="sprigcast-sprout-programs", daemon=True).start()

    def _read(self) -> None:
        try:
            from sprigcast.sources.app_audio import running_processes

            self.found = {plain_name(name) for _pid, _parent, name in running_processes()}
        except Exception:
            log.debug("sprouts: the open programs couldn't be read", exc_info=True)
        finally:
            self.busy = False
