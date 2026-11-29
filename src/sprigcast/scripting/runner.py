"""The helper process scripts run in, and what a script sees of SprigCast (the `seed` module it imports).

A script is one Python file. Its first docstring line names it ("Bloom Rotator: switches between blooms on a
timer"). It declares its settings, then hooks functions to events and timers:

    \"\"\"Bloom Rotator: switches between blooms on a timer.\"\"\"
    import seed

    seed.number("every", "Every", 30, low=1, high=3600, unit="seconds")

    @seed.every("every")              # a number of seconds, or the key of a number setting
    def turn():
        blooms = seed.do("bloom.list")["blooms"]
        ...
        seed.do("bloom.show", bloom=name)

    @seed.on("stream.changed")        # any SprigCast API event
    def changed(data):
        seed.note("Live" if data.get("live") else "Off air")

Each script has a thread of its own here: its file is run there, and its timers and event functions are called
there one at a time. A function that raises stops that script alone (it is told to SprigCast with the line). One
that doesn't come back within HANG_S stops the whole helper, since a thread can't be stopped from outside:
SprigCast starts the helper again without that script.

Messages: SprigCast -> helper are JSON lines on stdin ({"op": "load", "id", "file", "settings"}, unload, settings,
event, reply, quit). Helper -> SprigCast are JSON lines on stdout: "about" (title, words, settings), "state"
(growing or wilted, with why), "do" (an action to run, answered by a reply), "note" (a line for the window).
"""

from __future__ import annotations

import heapq
import itertools
import json
import os
import queue
import sys
import threading
import time
import traceback
import types
from pathlib import Path
from typing import Any, Callable

AUTHOR_MODULE = "seed"  # what a script imports
HANG_S = 10.0  # a function still running after this long: the helper stops, and starts again without its script
DO_TIMEOUT_S = 8.0  # how long an action's answer is waited for
SHORTEST_EVERY_S = 0.1  # timers no faster than this: a script is for tending, not for drawing
NOTE_CHARS = 300

_here = threading.local()  # .script: the script whose thread this is


class SeedError(Exception):
    """An action SprigCast refused (no such bloom, not allowed now...): str() is its plain-words reason."""


def _current() -> "Script":
    script = getattr(_here, "script", None)
    if script is None:
        raise SeedError("Call this from the script itself or one of its functions, not from another thread.")
    return script


def plain_error(exc: BaseException, file: str) -> str:
    """ "Stopped at line 12: name 'blom' is not defined": the last line of the script's own file in the traceback."""
    line = None
    for frame in traceback.extract_tb(exc.__traceback__):
        if frame.filename == file:
            line = frame.lineno
    if isinstance(exc, SyntaxError) and exc.filename == file:
        line = exc.lineno
        words = exc.msg
    else:
        words = str(exc) or type(exc).__name__
    return f"Stopped at line {line}: {words}" if line else f"Stopped: {words}"


class Script:
    def __init__(self, sid: str, file: str, settings: dict[str, Any], send: Callable[[dict], None]):
        self.id, self.file, self.send = sid, file, send
        self.values: dict[str, Any] = dict(settings)
        self.fields: list[dict[str, Any]] = []
        self.handlers: dict[str, list[Callable]] = {}
        self.on_stop: list[Callable] = []
        self.on_change: list[Callable] = []
        self.todo: queue.Queue = queue.Queue()
        self.timers: list[tuple[float, int, Callable, Any]] = []  # (when, order, fn, every or None)
        self._order = itertools.count()
        self.busy_since: float | None = None
        self.ran = False  # since the watch last looked (see serve): it ran, so memory that grew may be its
        self.grew = 0.0  # MB the helper grew while this script was running
        self.stopped = False
        self._answers: dict[int, tuple[threading.Event, list]] = {}
        self._n = itertools.count(1)
        self.thread = threading.Thread(target=self._run, name=f"seed-{sid}", daemon=True)

    # What the script calls (through the module it imports) -------------------------------------------

    def field(self, kind: str, key: str, label: str, default: Any, **more: Any) -> None:
        self.fields.append({"key": key, "label": label, "kind": kind, "default": default,
                            **{k: v for k, v in more.items() if v is not None}})
        self.values.setdefault(key, default)

    def get(self, key: str) -> Any:
        if key not in self.values:
            raise SeedError(f"No setting called {key!r}.")
        return self.values[key]

    def do(self, name: str, data: dict[str, Any]) -> Any:
        n = next(self._n)
        done, box = threading.Event(), []
        self._answers[n] = (done, box)
        self.send({"op": "do", "seed": self.id, "n": n, "name": name, "data": data})
        waited = done.wait(DO_TIMEOUT_S)
        self._answers.pop(n, None)
        if not waited:
            raise SeedError(f"SprigCast didn't answer {name} in time.")
        ok, result = box[0]
        if not ok:
            raise SeedError(str(result))
        return result

    def answer(self, n: int, ok: bool, result: Any) -> None:
        waiting = self._answers.get(n)
        if waiting is not None:
            waiting[1].append((ok, result))
            waiting[0].set()

    def note(self, text: Any) -> None:
        text = str(text).strip()
        if text:
            self.send({"op": "note", "seed": self.id, "text": text[:NOTE_CHARS]})

    def later(self, seconds: float, fn: Callable, every: Any = None) -> None:
        heapq.heappush(self.timers, (time.monotonic() + max(0.0, float(seconds)), next(self._order), fn, every))

    def gap(self, every: Any) -> float:
        """A timer's gap: a number, or the key of a number setting (read each round, so a change is followed)."""
        seconds = self.get(every) if isinstance(every, str) else every
        return max(SHORTEST_EVERY_S, float(seconds))

    # Its thread ---------------------------------------------------------------------------------------

    def _call(self, fn: Callable, *args: Any) -> None:
        self.busy_since = time.monotonic()
        self.ran = self.ran or fn != self._heard  # an event it has no function for isn't its running
        try:
            fn(*args)
        finally:
            self.busy_since = None

    def _run(self) -> None:
        _here.script = self
        try:
            source = Path(self.file).read_text(encoding="utf-8")
            code = compile(source, self.file, "exec")
            space: dict[str, Any] = {"__name__": f"seed_{self.id}", "__file__": self.file}
            self._call(exec, code, space)
            doc = (space.get("__doc__") or "").strip().splitlines()
            first = doc[0].strip() if doc else ""
            title, _, about = first.partition(":")
            self.send({"op": "about", "seed": self.id, "title": title.strip(),
                       "about": about.strip().rstrip("."), "settings": self.fields})
            self.send({"op": "state", "seed": self.id, "state": "growing"})
            while not self.stopped:
                wait = None
                if self.timers:
                    wait = max(0.0, self.timers[0][0] - time.monotonic())
                try:
                    job = self.todo.get(timeout=wait)
                except queue.Empty:
                    job = None
                if self.stopped:
                    break
                if job is not None:
                    self._call(*job)
                while self.timers and self.timers[0][0] <= time.monotonic() and not self.stopped:
                    _when, _order, fn, every = heapq.heappop(self.timers)
                    self._call(fn)
                    if every is not None:
                        self.later(self.gap(every), fn, every)
            for fn in self.on_stop:
                self._call(fn)
        except BaseException as exc:  # noqa: BLE001 (a script may raise anything, SystemExit too)
            self.stopped = True
            self.send({"op": "state", "seed": self.id, "state": "wilted", "error": plain_error(exc, self.file)})

    def event(self, name: str, data: dict[str, Any]) -> None:
        self.todo.put((self._heard, name, data))  # looked up on its own thread: its file may still be running

    def _heard(self, name: str, data: dict[str, Any]) -> None:
        for fn in self.handlers.get(name, []) + (self.handlers.get(name.split(".", 1)[0], []) if "." in name else []):
            self.ran = True
            fn(data)

    def changed(self, settings: dict[str, Any]) -> None:
        self.values.update(settings)
        for fn in self.on_change:
            self.todo.put((fn,))

    def stop(self) -> None:
        self.stopped = True
        self.todo.put(None)


def author_module() -> types.ModuleType:
    """The `seed` module: every call finds the script whose thread it is called on."""
    m = types.ModuleType(AUTHOR_MODULE)
    m.__doc__ = "What a script can do in SprigCast. See the guide: Tools, then the scripts window, then Guide."
    m.Error = SeedError

    def number(key: str, label: str, default: float = 0, low: float | None = None, high: float | None = None,
               unit: str | None = None) -> None:
        _current().field("number", key, label, default, low=low, high=high, unit=unit)

    def text(key: str, label: str, default: str = "") -> None:
        _current().field("text", key, label, default)

    def toggle(key: str, label: str, default: bool = False) -> None:
        _current().field("toggle", key, label, bool(default))

    def choice(key: str, label: str, options: list[str], default: str | None = None) -> None:
        options = [str(o) for o in options]
        _current().field("choice", key, label, default if default in options else (options[0] if options else ""),
                         options=options)

    def bloom(key: str, label: str = "Bloom") -> None:
        _current().field("bloom", key, label, "")

    def blooms(key: str, label: str = "Blooms") -> None:
        _current().field("blooms", key, label, [])

    def leaf(key: str, label: str = "Leaf", kind: str | None = None) -> None:
        _current().field("leaf", key, label, "", leaf_kind=kind)

    def get(key: str) -> Any:
        return _current().get(key)

    def do(name: str, **data: Any) -> Any:
        return _current().do(name, data)

    def note(*words: Any) -> None:
        _current().note(" ".join(str(w) for w in words))

    def on(event: str) -> Callable:
        def hook(fn: Callable) -> Callable:
            _current().handlers.setdefault(event, []).append(fn)
            return fn
        return hook

    def every(seconds: Any) -> Callable:
        def hook(fn: Callable) -> Callable:
            script = _current()
            script.later(script.gap(seconds), fn, seconds)
            return fn
        return hook

    def after(seconds: float, fn: Callable) -> None:
        _current().later(seconds, fn)

    def stop(fn: Callable) -> Callable:
        _current().on_stop.append(fn)
        return fn

    def changed(fn: Callable) -> Callable:
        _current().on_change.append(fn)
        return fn

    for f in (number, text, toggle, choice, bloom, blooms, leaf, get, do, note, on, every, after, stop, changed):
        setattr(m, f.__name__, f)
    return m


class _Notes:
    """print() in a script becomes a note, one per line; the real stdout carries only messages."""

    def __init__(self, other=None):
        self.other = other  # where words from threads that aren't a script's go (nowhere in the real helper)

    def write(self, text: str) -> int:
        script = getattr(_here, "script", None)
        if script is None:
            if self.other is not None:
                self.other.write(text)
            return len(text)
        held = getattr(_here, "line", "") + text
        *lines, _here.line = held.split("\n")
        for line in lines:
            script.note(line)
        return len(text)

    def flush(self) -> None:
        pass


MEMORY_MB = 400.0  # the helper may grow this far; past it the Seed that grew it most is stopped (tester row 79:
# a Seed that kept 20 MB twice a second took the helper to 5 GB with nothing said, enough to starve a 4 GB PC)


TRACE_FRAMES = 12  # how far up a Seed's own line is looked for, when a library it called made the memory


def memory_mb() -> float:
    """The helper's size now, or 0 when it can't be read."""
    try:
        import psutil

        return psutil.Process().memory_info().rss / 1_048_576
    except Exception:  # noqa: BLE001 (no psutil here, or the read was refused: no guard then)
        return 0.0


def serve(stdin=None, stdout=None, hang_s: float = HANG_S, leave: Callable[[int], None] = os._exit,
          memory_mb: Callable[[], float] = memory_mb, memory_cap: float = MEMORY_MB) -> None:
    stdin = stdin or sys.stdin.buffer
    out = stdout or sys.stdout.buffer
    lock = threading.Lock()

    def send(message: dict) -> None:
        try:
            with lock:
                out.write((json.dumps(message, default=str) + "\n").encode())
                out.flush()
        except (OSError, ValueError):
            pass  # SprigCast is gone: the read loop ends next

    sys.modules[AUTHOR_MODULE] = author_module()
    real = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = _Notes(None if stdout is None else real[0])  # type: ignore[assignment]
    scripts: dict[str, Script] = {}
    over = threading.Event()

    tracing = [False]

    def kept_most(running: list) -> Script | None:
        """The Seed whose own lines hold the most memory made since the watch began counting, or None when
        nothing was counted. Who was running when the helper grew is only a guess: with many Seeds at once it
        blamed two that keep nothing before the one that did (tester row 84)."""
        import tracemalloc

        if not tracemalloc.is_tracing():
            return None
        by_file = {script.file: script for script in running}
        holds: dict[str, int] = {}
        for stat in tracemalloc.take_snapshot().statistics("traceback"):
            for frame in stat.traceback:
                if frame.filename in by_file:
                    holds[frame.filename] = holds.get(frame.filename, 0) + stat.size
                    break
        if not holds:
            return None
        return by_file[max(holds, key=holds.__getitem__)]

    def too_big(size: float, before: float) -> bool:
        """Past half the cap, Python counts which file's lines keep memory; past the cap, the Seed that keeps
        the most is stopped (or, with nothing counted, the one running most while the helper grew)."""
        import tracemalloc

        running = [s for s in scripts.values() if not s.stopped]
        for script in running:
            if (script.ran or script.busy_since is not None) and size > before:
                script.grew += size - before
            script.ran = False
        if size > memory_cap / 2 and not tracing[0] and not tracemalloc.is_tracing():
            tracing[0] = True
            tracemalloc.start(TRACE_FRAMES)  # slows a Seed's allocations a little, so only once it matters
        if size <= memory_cap or not running:
            return False
        worst = kept_most(running) or max(running, key=lambda s: s.grew)
        if tracing[0]:
            tracemalloc.stop()
        send({"op": "state", "seed": worst.id, "state": "wilted", "big": True,
              "error": f"Stopped: Seeds were using over {memory_cap:g} MB of memory, and this one kept the most"})
        leave(4)
        return True

    def watch() -> None:
        size = memory_mb()
        while not over.wait(0.5):
            before, size = size, memory_mb()
            if too_big(size, before):
                return
            now = time.monotonic()
            for script in list(scripts.values()):
                since = script.busy_since
                if since is not None and not script.stopped and now - since > hang_s:
                    send({"op": "state", "seed": script.id, "state": "wilted", "hung": True,
                          "error": f"Stopped: it was busy for over {hang_s:g} seconds (a loop that never ends?)"})
                    leave(3)
                    return

    threading.Thread(target=watch, name="seed-watch", daemon=True).start()
    try:
        for raw in iter(stdin.readline, b""):
            try:
                message = json.loads(raw)
                op = message.get("op")
            except (ValueError, AttributeError):
                continue
            if op == "quit":
                break
            sid = str(message.get("id", ""))
            if op == "load":
                old = scripts.pop(sid, None)
                if old is not None:
                    old.stop()
                script = scripts[sid] = Script(sid, str(message.get("file", "")), message.get("settings") or {}, send)
                script.thread.start()
            elif op == "unload":
                old = scripts.pop(sid, None)
                if old is not None:
                    old.stop()
            elif op == "settings" and sid in scripts:
                scripts[sid].changed(message.get("settings") or {})
            elif op == "event":
                for script in list(scripts.values()):
                    if not script.stopped:
                        script.event(str(message.get("name", "")), message.get("data") or {})
            elif op == "reply" and sid in scripts:
                scripts[sid].answer(int(message.get("n", 0)), bool(message.get("ok")), message.get("result"))
    finally:
        over.set()
        for script in scripts.values():
            script.stop()
        for script in scripts.values():
            script.thread.join(1.0)
        sys.stdout, sys.stderr = real
