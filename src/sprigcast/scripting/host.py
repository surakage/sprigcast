"""The scripts seen from SprigCast: which are in the folder, which are on, and the helper process they run in.

The helper (runner.py) starts with the first script switched on and stops with the last one switched off, so
scripts cost nothing until one is used. What a script asks SprigCast to do is run here on the window's thread,
through the same actions connected apps use, and it hears the same events (API 1 names), with no door open.

A script that raises is switched off with its reason. One that never comes back takes the helper down with it:
the helper starts again without that script. A helper that keeps stopping by itself is left stopped.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import threading
import time
import weakref
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QSettings, QTimer, Signal

log = logging.getLogger(__name__)

ON_KEY, VALUES_KEY, FIELDS_KEY = "scripts/on", "scripts/values", "scripts/fields"
NOTES_KEPT = 200
RESTART_MS = 1500
RESTARTS_ALLOWED = 4  # within RESTART_WINDOW_S; more than that and the helper is left stopped
RESTART_WINDOW_S = 60.0


def helper_command() -> list[str]:
    code = ("import sys; sys.path[:0] = [p for p in sys.argv[1:] if p]; "
            "from sprigcast.scripting.runner import serve; serve()")
    return [sys.executable, "-I", "-c", code, *[p for p in sys.path if p and Path(p).is_dir()]]


def title_from(stem: str) -> str:
    """bloom_rotator -> Bloom Rotator: a script's name until it has said its own."""
    return " ".join(w.capitalize() for w in stem.replace("-", "_").split("_") if w) or stem


def named_in(path: Path) -> tuple[str, str]:
    """(title, about) from a script's first docstring line ("Bloom Rotator: switches blooms on a timer"), read
    without running it. ("", "") when it has none or can't be read."""
    import ast

    try:
        if path.stat().st_size > 512_000:
            return "", ""
        doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or ""
    except (OSError, ValueError, SyntaxError):
        return "", ""
    first = doc.strip().splitlines()[0] if doc.strip() else ""
    title, _, about = first.partition(":")
    return title.strip(), about.strip().rstrip(".")


@dataclass
class Entry:
    id: str
    file: Path
    title: str
    about: str = ""
    fields: list[dict[str, Any]] = field(default_factory=list)
    state: str = "resting"  # resting (off), growing (running) or wilted (stopped by a mistake)
    error: str = ""
    on: bool = False
    values: dict[str, Any] = field(default_factory=dict)


class ScriptHost(QObject):
    changed = Signal()  # the list, a state or a script's settings changed
    noted = Signal(object)  # (time.time(), title, text): one more line for the window

    def __init__(self, folder: Path, control, parent: QObject | None = None, command: list[str] | None = None,
                 settings: QSettings | None = None):
        super().__init__(parent)
        self.folder, self.control = Path(folder), control
        self.command = command or helper_command()
        self.settings = settings if settings is not None else QSettings()
        self.entries: dict[str, Entry] = {}
        self.notes: deque[tuple[float, str, str]] = deque(maxlen=NOTES_KEPT)
        self.proc: subprocess.Popen | None = None
        self._send_lock = threading.Lock()
        self._stops: deque[float] = deque(maxlen=RESTARTS_ALLOWED + 1)
        self._shut = False
        _pipe()  # made on the window's thread, before any pipe thread can need it
        self.refresh()

    # What's there, and what's on -------------------------------------------------------------------

    def _saved_on(self) -> set[str]:
        try:
            return set(json.loads(str(self.settings.value(ON_KEY, "[]") or "[]")))
        except (ValueError, TypeError):
            return set()

    def _saved_values(self, sid: str) -> dict[str, Any]:
        try:
            got = json.loads(str(self.settings.value(f"{VALUES_KEY}/{sid}", "{}") or "{}"))
        except (ValueError, TypeError):
            return {}
        return got if isinstance(got, dict) else {}

    def _saved_fields(self, sid: str) -> list[dict[str, Any]]:
        try:
            got = json.loads(str(self.settings.value(f"{FIELDS_KEY}/{sid}", "[]") or "[]"))
        except (ValueError, TypeError):
            return []
        return [f for f in got if isinstance(f, dict) and "key" in f] if isinstance(got, list) else []

    def refresh(self) -> None:
        """Read the folder again: new files appear (off), removed ones go (and stop)."""
        try:
            files = sorted(p for p in self.folder.glob("*.py") if not p.name.startswith("_"))
        except OSError:
            files = []
        on = self._saved_on()
        found = {p.stem: p for p in files}
        for sid in [s for s in self.entries if s not in found]:
            gone = self.entries.pop(sid)
            if gone.state == "growing":
                self._send({"op": "unload", "id": sid})
        for sid, path in found.items():
            if sid not in self.entries:
                entry = self.entries[sid] = Entry(sid, path, title_from(sid), on=sid in on,
                                                  values=self._saved_values(sid))
                entry.fields = self._saved_fields(sid)  # as it last declared them: shown while it rests
            entry = self.entries[sid]
            if entry.state != "growing":  # (a running one has said its own)
                title, about = named_in(path)
                entry.title, entry.about = title or title_from(sid), about
        self._match()
        self.changed.emit()

    def listed(self) -> list[Entry]:
        return sorted(self.entries.values(), key=lambda e: e.title.lower())

    def set_on(self, sid: str, on: bool) -> None:
        entry = self.entries.get(sid)
        if entry is None:
            return
        entry.on = on
        if on:
            entry.error = ""
            self._stops.clear()  # switched on by hand: the helper may be tried again
        self.settings.setValue(ON_KEY, json.dumps(sorted(e.id for e in self.entries.values() if e.on)))
        if not on:
            if entry.state == "growing":
                self._send({"op": "unload", "id": sid})
            entry.state = "resting"
        self._match()
        self.changed.emit()

    def set_values(self, sid: str, values: dict[str, Any]) -> None:
        entry = self.entries.get(sid)
        if entry is None:
            return
        entry.values.update(values)
        self.settings.setValue(f"{VALUES_KEY}/{sid}", json.dumps(entry.values, default=str))
        if entry.state == "growing":
            self._send({"op": "settings", "id": sid, "settings": values})

    def reload(self) -> None:
        """Read every running script's file again (after an edit), and look for new files."""
        for entry in self.entries.values():
            if entry.on:
                entry.error = ""
                if self._running():
                    self._load(entry)
        self._stops.clear()
        self.refresh()

    # The helper -------------------------------------------------------------------------------------

    def _running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def _match(self) -> None:
        """Start the helper if a script is on and it isn't running; stop it when none is."""
        wanted = [e for e in self.entries.values() if e.on and e.state != "wilted"]
        if not wanted:
            self._stop_helper()
            return
        if self._shut or self._running():
            for entry in wanted:
                if entry.state == "resting" and self._running():
                    self._load(entry)
            return
        if len(self._stops) > RESTARTS_ALLOWED and time.monotonic() - self._stops[0] < RESTART_WINDOW_S:
            return
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            self.proc = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)
        except OSError as exc:
            log.warning("scripts: the helper didn't start: %s", exc)
            self.proc = None
            return
        log.info("scripts: helper started (pid %s) for %d script(s)", self.proc.pid, len(wanted))
        threading.Thread(target=_read, args=(weakref.ref(self), self.proc, _pipe()), name="sprigcast-scripts-pipe",
                         daemon=True).start()
        self.control.listen(self._event)
        for entry in wanted:
            self._load(entry)

    def _load(self, entry: Entry) -> None:
        entry.state = "growing"  # until it says otherwise
        self._send({"op": "load", "id": entry.id, "file": str(entry.file), "settings": entry.values})

    def _stop_helper(self) -> None:
        proc, self.proc = self.proc, None
        self.control.unlisten(self._event)
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                proc.stdin.write(b'{"op": "quit"}\n')
                proc.stdin.flush()
                proc.stdin.close()
        except (OSError, ValueError):
            pass
        threading.Thread(target=_see_out, args=(proc,), name="sprigcast-scripts-stop", daemon=True).start()

    def shutdown(self) -> None:
        self._shut = True
        self._stop_helper()

    def _send(self, message: dict) -> None:
        proc = self.proc
        if proc is None or proc.stdin is None:
            return
        try:
            with self._send_lock:
                proc.stdin.write((json.dumps(message, default=str) + "\n").encode())
                proc.stdin.flush()
        except (OSError, ValueError):
            pass  # it stopped: the pipe reader tells

    def _event(self, name: str, data: dict[str, Any]) -> None:
        if self._running():
            from sprigcast.control.native import camel_out

            self._send({"op": "event", "name": name, "data": camel_out(data)})

    # What the helper says (on the window's thread) ----------------------------------------------------

    def _on_message(self, proc, message) -> None:
        if proc is not self.proc:
            return  # an older helper's last words
        if message is None:
            self._helper_stopped()
            return
        entry = self.entries.get(str(message.get("seed", "")))
        op = message.get("op")
        if entry is None:
            return
        if op == "about":
            entry.title = str(message.get("title") or entry.title)
            entry.about = str(message.get("about") or entry.about)
            fields = message.get("settings")
            entry.fields = [f for f in fields if isinstance(f, dict) and "key" in f] if isinstance(fields, list) else []
            for f in entry.fields:
                entry.values.setdefault(f["key"], f.get("default"))
            self.settings.setValue(f"{FIELDS_KEY}/{entry.id}", json.dumps(entry.fields, default=str))
            self.changed.emit()
        elif op == "state":
            entry.state = "wilted" if message.get("state") == "wilted" else "growing"
            entry.error = str(message.get("error") or "") if entry.state == "wilted" else ""
            if entry.state == "wilted":
                why = ("it never came back" if message.get("hung")
                       else "too much memory" if message.get("big") else "a mistake in it")
                log.info("scripts: %s stopped (%s)", entry.file.name, why)  # the file's name, never what's in it
                self._note(entry, entry.error)
                self._send({"op": "unload", "id": entry.id})
            self.changed.emit()
        elif op == "note":
            self._note(entry, str(message.get("text") or ""))
        elif op == "do":
            ok, result = self._do(str(message.get("name") or ""), message.get("data"))
            self._send({"op": "reply", "id": entry.id, "n": message.get("n"), "ok": ok, "result": result})

    def _do(self, name: str, data: Any) -> tuple[bool, Any]:
        from sprigcast.control.native import ApiError, Later, camel_out

        try:
            result = self.control.native.run(name, data if isinstance(data, dict) else {})
        except ApiError as exc:
            return False, exc.message
        except Exception:
            log.exception("scripts: an action failed")
            return False, "SprigCast couldn't do that."
        self.control.soon()
        if isinstance(result, Later):
            return False, "That action takes a while and isn't open to scripts yet."
        return True, camel_out(result)

    def _note(self, entry: Entry, text: str) -> None:
        if text:
            line = (time.time(), entry.title, text)
            self.notes.append(line)
            self.noted.emit(line)

    def _helper_stopped(self) -> None:
        self.proc = None
        self.control.unlisten(self._event)
        if self._shut:
            return
        for entry in self.entries.values():
            if entry.state == "growing":
                entry.state = "resting"  # loaded again when the helper is back
        self._stops.append(time.monotonic())
        if len(self._stops) > RESTARTS_ALLOWED and time.monotonic() - self._stops[0] < RESTART_WINDOW_S:
            log.warning("scripts: the helper stopped %d times in a minute; left stopped", len(self._stops))
            for entry in self.entries.values():
                if entry.on and entry.state != "wilted":
                    entry.state, entry.error = "wilted", "Stopped: the helper kept closing. Reload to try again."
        elif any(e.on and e.state != "wilted" for e in self.entries.values()):
            log.info("scripts: the helper stopped; starting it again")
            QTimer.singleShot(RESTART_MS, self._match)
        self.changed.emit()


class _Pipe(QObject):
    """Carries the helper's lines from its pipe thread to the window's thread. It lives as long as SprigCast, so a
    pipe thread never holds a ScriptHost: a host let go while its old helper's pipe was still open was freed on that
    thread when the thread ended, while the window's thread delivered a line to it (a crash in CI:
    test_scripting_host, PyObject_GetAttr in a queued call)."""

    got = Signal(object, object, object)  # (weak ref to the host, helper process, message or None: pipe closed)

    def __init__(self):
        super().__init__()
        self.got.connect(_deliver)


_PIPES: list[_Pipe] = []


def _pipe() -> _Pipe:
    if not _PIPES:
        _PIPES.append(_Pipe())
    return _PIPES[0]


def _deliver(host_ref, proc, message) -> None:
    host = host_ref()
    if host is not None:
        host._on_message(proc, message)


def _read(host_ref, proc: subprocess.Popen, pipe: _Pipe) -> None:
    """The pipe thread: each line the helper writes, handed to the window's thread. Holds only a weak ref."""
    try:
        for raw in iter(proc.stdout.readline, b""):
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            if isinstance(message, dict):  # (never host_ref() here: a ref made on this thread could be the last)
                pipe.got.emit(host_ref, proc, message)
    except (OSError, ValueError):
        pass
    try:
        pipe.got.emit(host_ref, proc, None)
    except RuntimeError:
        pass  # SprigCast is closing


def _see_out(proc: subprocess.Popen) -> None:
    try:
        proc.wait(3)
    except subprocess.TimeoutExpired:
        proc.kill()
