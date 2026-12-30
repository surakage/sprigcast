"""Web pages in their own process, so a page can never freeze SprigCast: SprigCastPages (native/pages, CEF on the
newest Chromium). SprigCast reads each page's newest picture from shared memory (a memory copy, no waiting) and its
sound from a pipe.

The program starts with the first page and ends LINGER_S after the last one closes (a bloom switch back to it
doesn't start Chromium again). If it stops, it starts again and opens the same pages.

Messages: SprigCast -> SprigCastPages are JSON lines on its stdin ({"op": "open", "id": ..., "settings": ...,
"page": cef_pages.page_spec}, close, pause, reload, state, eval, input, videos, local_ips, quit). SprigCastPages ->
SprigCast are length-prefixed JSON on its stdout, sometimes followed by bytes: "frames" (a page's shared memory
block), "sound" (float32 stereo, 48 kHz), "sound_on", "note" (the page said its video can't play), "console",
"cursor", "result" (an eval's answer), "log". plugin_helper.py speaks the same framing.
"""

from __future__ import annotations

import json
import logging
import os
import struct
import subprocess
import sys
import threading
import time
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

PAGE_MEMORY_EVERY_S = 1800.0  # each open page's script memory goes in the log this often (Dew: which page grows)
START_SLOW_MS = 50.0  # a helper start slower than this is logged with how long it took
LINGER_S = 90.0  # the helper stays this long after its last page closed, then ends (its memory goes back)
RESTART_AFTER_S = 2.0  # a helper that stopped is started again this long after, with the same pages
HELPER_DOWN = "Page helper keeps stopping"  # a page's status while its helper ends at start again and again
HEALED = "Reloaded itself"  # a page's status for HEALED_SHOWN_S after SprigCastPages fixed it ("...: it froze")
HEALED_SHOWN_S = 600.0
SANDBOX_OFF_AFTER = 2  # quick ends in a row before the helper starts without Chromium's sandbox
QUICK_END_S = 10.0  # a helper that ends sooner than this after its start waits twice as long each time...
RESTART_MOST_S = 60.0  # ...up to this (Maple, build 15: a Mac helper that ended at once restarted every 2 s)
HEADER = 64  # bytes before the two picture slots: seq (u64), width, height, slot, texture number (u32 each)
SLOT_BYTES_AT = 32  # then, here, the size of one slot (u64): where the second one starts
ON_CARD = 2  # the slot of a picture drawn on the card (a texture the engine copies), not in the slots


def _attach(name: str):
    """Open the helper's shared memory block by name, without Python's resource tracker owning it."""
    from multiprocessing import shared_memory

    shm = shared_memory.SharedMemory(name=name, create=False)
    if os.name != "nt":
        try:
            from multiprocessing import resource_tracker

            resource_tracker.unregister(shm._name, "shared_memory")  # the helper made it: it removes it
        except Exception:  # noqa: BLE001
            pass
    return shm


class FrameSlot:
    """One page's newest picture in shared memory: two slots, written in turn, with a counter.

    The helper writes the slot not being read, then the size, the slot number and last the counter. SprigCast
    reads the counter, copies the slot, and reads the counter again: a picture overwritten while it was copied
    (two newer ones in that time) is skipped and the next one taken."""

    def __init__(self, shm, owner: bool):
        self.shm, self.owner = shm, owner
        self.buf = shm.buf
        # The slot size its maker wrote, never worked out from the block's size: Windows gives whoever opens a
        # block its size rounded up to whole pages, the maker the size asked for. Halving each one's own size put
        # the second slot 2016 bytes apart for a 1920x1080 page, so every other picture read from memory came out
        # 504 pixels to the side and wrapped around (the user's recording, 2026-11-19).
        room = (len(self.buf) - HEADER) // 2
        said = struct.unpack_from("<Q", self.buf, SLOT_BYTES_AT)[0]
        self.capacity = said if 0 < said <= room else room
        self.seen = 0
        self.peeked = 0

    @classmethod
    def create(cls, name: str, pixels: int) -> "FrameSlot":
        from multiprocessing import shared_memory

        shm = shared_memory.SharedMemory(name=name, create=True, size=HEADER + 2 * pixels * 4)
        shm.buf[:HEADER] = bytes(HEADER)
        struct.pack_into("<Q", shm.buf, SLOT_BYTES_AT, pixels * 4)
        return cls(shm, owner=True)

    def write(self, frame: np.ndarray) -> bool:
        h, w = frame.shape[:2]
        size = w * h * 4
        if size > self.capacity:
            return False
        seq = struct.unpack_from("<Q", self.buf, 0)[0] + 1
        slot = seq % 2
        start = HEADER + slot * self.capacity
        self.buf[start:start + size] = np.ascontiguousarray(frame, dtype=np.uint8).reshape(-1).data
        struct.pack_into("<IIII", self.buf, 8, w, h, slot, 0)
        struct.pack_into("<Q", self.buf, 0, seq)
        return True

    def mark_on_card(self, w: int, h: int, texture: int) -> None:
        """A picture drawn on the card into texture number ``texture`` (shared as "<name>-tex<n>", see
        the engine copies it there); nothing is in the slots."""
        seq = struct.unpack_from("<Q", self.buf, 0)[0] + 1
        struct.pack_into("<IIII", self.buf, 8, w, h, ON_CARD, texture)
        struct.pack_into("<Q", self.buf, 0, seq)

    def on_card(self) -> bool:
        """The newest picture is on the card (the engine takes it there), not in the slots."""
        return struct.unpack_from("<Q", self.buf, 0)[0] != 0 and struct.unpack_from("<I", self.buf, 16)[0] == ON_CARD

    def painted(self) -> bool:
        """A picture newer than the last time this was asked (taken or not)."""
        seq = struct.unpack_from("<Q", self.buf, 0)[0]
        new, self.peeked = seq != self.peeked and seq != 0, seq
        return new

    def read(self) -> np.ndarray | None:
        """The newest picture if there's one SprigCast hasn't taken, else None."""
        seq = struct.unpack_from("<Q", self.buf, 0)[0]
        if seq == self.seen or seq == 0:
            return None
        w, h, slot, _ = struct.unpack_from("<IIII", self.buf, 8)
        size = w * h * 4
        if not w or not h or size > self.capacity or slot > 1:
            return None  # on the card (slot 2): not in memory; the helper sends one when asked (want_memory)
        start = HEADER + slot * self.capacity
        frame = np.frombuffer(self.buf, dtype=np.uint8, count=size, offset=start).reshape(h, w, 4).copy()
        if struct.unpack_from("<Q", self.buf, 0)[0] > seq + 1:
            return None  # overwritten while copied: the next one comes in a moment
        self.seen = seq
        return frame

    def close(self) -> None:
        self.buf = None
        try:
            self.shm.close()
        except BufferError:  # a view still out: the block goes when the process does
            pass
        if self.owner:
            try:
                self.shm.unlink()
            except FileNotFoundError:
                pass


def _write_message(stream, lock: threading.Lock, header: dict, payload: bytes = b"") -> None:
    data = json.dumps(header).encode()
    with lock:
        stream.write(struct.pack("<II", len(data), len(payload)) + data + payload)
        stream.flush()


def _read_message(stream) -> tuple[dict, bytes]:
    head = stream.read(8)
    if len(head) < 8:
        raise EOFError
    n, m = struct.unpack("<II", head)
    data = stream.read(n)
    payload = stream.read(m) if m else b""
    if len(data) < n or len(payload) < m:
        raise EOFError
    return json.loads(data), payload


class RemoteHost:
    """The pages, in the helper. The calls sources/browser.Host names; open, close,
    pause, take and read_audio may come from any thread."""

    def __init__(self, command: list[str] | None = None):
        from sprigcast.app import cef_pages

        self.cef = cef_pages.helper_path()  # SprigCastPages (native/pages, CEF); None: not here, pages can't open
        self.command = command  # another program speaking the same messages (the tests' stand-in), else SprigCastPages
        self._asks = 0
        self._answers: dict[int, tuple[threading.Event, list]] = {}  # eval ask number -> (answered, [ok, payload])
        self._cursors: dict[str, int] = {}  # source id -> Chromium's cursor type over it (cef_view)
        self._interacting: dict[str, Any] = {}  # source id -> its Interact window (CEF pages)
        self.state_of = None  # callable: what pages see in window.sprigcast (set by the window)
        self._state: dict[str, Any] = {}
        self._wanted: dict[str, dict] = {}  # source id -> settings of each open page
        self._paused: dict[str, bool] = {}
        self._frames: dict[str, FrameSlot] = {}
        self._sounds: dict[str, Any] = {}  # source id -> PageSound (fed from the pipe, read by the mixer)
        self._notes: dict[str, str] = {}  # source id -> what its page said is wrong (a video that can't play)
        self._healed: dict[str, tuple[float, str]] = {}  # source id -> (when, why) SprigCastPages last fixed it
        self._lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._outbox: list[tuple[Any, bytes]] = []  # (helper process, line) waiting for the sending thread
        self._outbox_ready = threading.Condition(self._send_lock)
        self._sender: threading.Thread | None = None
        self.proc: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None
        self._empty_since: float | None = None
        self._linger_timer: threading.Timer | None = None
        self._shut = False
        self._timer = None
        self.starts = 0  # helpers started (a test, and the log, can tell a restart)
        self._started_at = 0.0  # when the running helper started (monotonic)
        self._quick_ends = 0  # helpers in a row that ended soon after their start
        self._sandbox_off = False  # started with --no-sandbox (it stopped at start again and again with it)
        self.card: tuple[int, int] | None = None  # the native engine's card (use_card): pages are drawn on it
        self._started_card: tuple[int, int] | None = None  # the card the running helper was given
        from PySide6.QtCore import QCoreApplication, QTimer

        if QCoreApplication.instance() is not None and threading.current_thread() is threading.main_thread():
            # The window's state, looked at once a second (nothing to do while no page is open)
            self._timer = QTimer()
            self._timer.timeout.connect(self._check_state)
            self._timer.start(1000)

    # The helper ------------------------------------------------------------------------------

    def _ensure(self) -> bool:
        with self._lock:
            if self._shut:
                return False
            if self.proc is not None and self.proc.poll() is None:
                return True
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            env = dict(os.environ)
            command = self.command
            if command is None:
                if self.cef is None:
                    return False
                from sprigcast.app import cef_pages

                command = cef_pages.command(self.cef, self.card)
                if self.starts == 0:  # the last run's, before this run's first helper starts it again
                    cef_pages.keep_log("chromium-previous.log")
                    threading.Thread(target=cef_pages.forget_qt_pages, name="sprigcast-old-pages",
                                     daemon=True).start()
                elif getattr(self, "_last_code", 0) not in (0, None):  # the one that just stopped
                    cef_pages.keep_log("chromium-stopped.log")
                if self._quick_ends >= SANDBOX_OFF_AFTER:  # (a test's stand-in command is left as it is)
                    if not self._sandbox_off:
                        log.warning("page helper: it stopped at start %d times in a row; starting it without "
                                    "Chromium's sandbox from now on", self._quick_ends)
                    self._sandbox_off = True
                if self._sandbox_off:
                    command = [*command, "--no-sandbox"]
            began = time.perf_counter()
            try:
                self.proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True, env=env)
            except OSError as exc:
                log.warning("browser helper didn't start: %s", exc)
                self.proc = None
                return False
            self.starts += 1
            self._started_at = time.monotonic()
            self._started_card = self.card
            from sprigcast.core import pacing

            pacing.helper_processes["page helper"] = self._pid  # its memory goes in the log next to SprigCast's
            from sprigcast.core import watchdog

            watchdog.restarters["page helper"] = self._watchdog_restart
            log.info("browser helper started (pid %s, CEF)", self.proc.pid)
            self._reader = threading.Thread(target=self._read, args=(self.proc,), name="sprigcast-browser-pipe",
                                            daemon=True)
            self._reader.start()
            if self._state:
                self._send({"op": "state", "state": self._state})
            from sprigcast.app import page_video

            videos = page_video.for_cef()  # MP4 clips this Chromium can't play, converted to WebM
            if videos is not None:
                self._send({"op": "videos", "port": videos.port, "secret": videos.secret})
            from sprigcast.app import guest

            # The guest page's calls find the guest on the same Wi-Fi (its own address, not a made-up one)
            self._send({"op": "local_ips", "urls": [guest.SERVER]})
            took = (time.perf_counter() - began) * 1000
            if took >= START_SLOW_MS:  # Dew b16: garden-switch holds came while the helper was starting again
                log.info("browser helper: starting it took %.0f ms on %s thread", took,
                         "the window" if threading.current_thread() is threading.main_thread() else "a helper")
            return True

    def _send(self, message: dict) -> None:
        """Queued for the sending thread: written here, a helper still starting (not reading yet) held the window
        on a full pipe ("the window didn't answer for 407 ms; browser_helper.py _send <- _check_state", PC
        2026-11-21)."""
        proc = self.proc
        if proc is None or proc.stdin is None:
            return
        line = (json.dumps(message) + "\n").encode()
        with self._outbox_ready:
            self._outbox.append((proc, line))
            if self._sender is None or not self._sender.is_alive():
                self._sender = threading.Thread(target=self._send_all, name="sprigcast-browser-send", daemon=True)
                self._sender.start()
            self._outbox_ready.notify()

    def _send_all(self) -> None:
        while True:
            with self._outbox_ready:
                if not self._outbox:
                    self._outbox_ready.wait(30.0)
                    if not self._outbox:
                        self._sender = None
                        return  # idle a while: a new one starts with the next message
                batch, self._outbox = self._outbox, []
            for proc, line in batch:
                try:
                    proc.stdin.write(line)
                    proc.stdin.flush()
                except (OSError, ValueError, AttributeError):
                    pass  # it stopped: the pipe reader starts it again

    def _watchdog_restart(self) -> None:
        """The watchdog's restart (core/watchdog.py): the helper ends; the pipe reader starts it again with its
        pages, as after any stop."""
        proc = self.proc
        if proc is not None and proc.poll() is None:
            self._by_watchdog = True
            proc.kill()

    def _pid(self) -> int | None:
        proc = self.proc
        return proc.pid if proc is not None and proc.poll() is None else None

    def _read(self, proc: subprocess.Popen) -> None:
        stream = proc.stdout
        try:
            while True:
                header, payload = _read_message(stream)
                self._on_message(header, payload)
        except (EOFError, OSError, ValueError):
            pass
        proc.wait()
        self._last_code = proc.returncode
        for pipe in (proc.stdout, proc.stdin):
            try:
                pipe.close()
            except (OSError, ValueError, AttributeError):
                pass
        with self._lock:
            if self.proc is not proc:
                return
            self.proc = None
            for slot in self._frames.values():
                slot.close()
            self._frames.clear()
            again = bool(self._wanted) and not self._shut
        if again:
            from sprigcast.core import windows_session

            if windows_session.noticed() or windows_session.ending(proc.returncode):
                # Windows is signing out or shutting down: it ended the helper, and a new one couldn't start
                # (report SC-YKNQEC). No restart: SprigCast closes with Windows instead.
                windows_session.notice(f"page helper ended, code {proc.returncode:#x}" if proc.returncode is not None
                                       and proc.returncode >= 0 else f"page helper ended, code {proc.returncode}")
                return
            if getattr(self, "_by_watchdog", False):
                self._by_watchdog = False
                log.info("browser helper restarted by the watchdog: opening its pages again")
            else:
                log.warning("browser helper stopped (code %s): starting it again", proc.returncode)
                from sprigcast.core import helper_health

                helper_health.note_restart("page helper", f"code {proc.returncode}")
            time.sleep(self._restart_wait(time.monotonic() - self._started_at))
            with self._lock:
                pages = list(self._wanted.items())
                if not pages or self._shut or not self._ensure():
                    return
                for source_id, settings in pages:
                    self._send(self._open_message(source_id, settings))
                    if self._paused.get(source_id):
                        self._send({"op": "pause", "id": source_id, "paused": True})

    def _restart_wait(self, lived: float) -> float:
        """How long to wait before starting a helper that ended after `lived` seconds: RESTART_AFTER_S, doubled for
        each helper in a row that ended within QUICK_END_S of its start, up to RESTART_MOST_S."""
        self._quick_ends = self._quick_ends + 1 if lived < QUICK_END_S else 0
        wait = min(RESTART_AFTER_S * 2 ** max(self._quick_ends - 1, 0), RESTART_MOST_S)
        if self._quick_ends > 1:
            log.warning("browser helper ended %.1f s after its start (%d times in a row): next start in %.0f s",
                        lived, self._quick_ends, wait)
        return wait

    def _on_message(self, header: dict, payload: bytes) -> None:
        kind, source_id = header.get("kind"), header.get("id", "")
        if kind == "frames":
            try:
                slot = FrameSlot(_attach(header["name"]), owner=False)
            except (OSError, ValueError, KeyError) as exc:
                log.warning("browser source %s: can't read its pictures (%s)", source_id, exc)
                return
            with self._lock:
                old = self._frames.pop(source_id, None)
                if source_id in self._wanted:
                    self._frames[source_id] = slot
                else:
                    slot.close()
            if old is not None:
                old.close()
        elif kind == "sound":
            sound = self._sounds.get(source_id)
            if sound is not None and payload:
                sound.write(np.frombuffer(payload, dtype=np.float32).reshape(-1, 2).copy())
        elif kind == "sound_on":
            self._set_sound(source_id, bool(header.get("on")))
        elif kind == "desktop":
            sound = self._sounds.get(source_id)
            if sound is not None:
                if not sound.on_desktop_reason:
                    log.info("browser source %s: its sound plays on desktop audio, so SprigCast can't mix or "
                             "measure it (%s)", source_id, header.get("reason", ""))
                sound.on_desktop_reason = str(header.get("reason", ""))
        elif kind == "note":
            with self._lock:
                if header.get("text"):
                    self._notes[source_id] = str(header["text"])
                else:
                    self._notes.pop(source_id, None)
        elif kind == "healed":  # SprigCastPages fixed a page on its own (it froze, crashed, lost its internet)
            with self._lock:
                self._healed[source_id] = (time.monotonic(), str(header.get("why", "")))
        elif kind == "console":  # SprigCastPages: what a page said in its console, for SprigCast to word
            self._console(source_id, str(header.get("text", "")), int(header.get("level", logging.INFO)))
        elif kind == "cursor":
            self._cursors[source_id] = int(header.get("type", 0))
        elif kind == "result":
            with self._lock:
                waiting = self._answers.get(int(header.get("ask", 0)))
            if waiting is not None:
                waiting[1][:] = [bool(header.get("ok")), payload]
                waiting[0].set()
        elif kind == "log":
            # The text as the message itself: the log's flood guard counts each kind of message (logbook.Floods), and
            # with one template every helper line was one kind, so busy pages crowded the rest out of today's log.
            log.log(int(header.get("level", logging.INFO)), "browser helper: " + str(header.get("text", "")).replace("%", "%%"))

    def _console(self, source_id: str, text: str, level: int) -> None:
        from sprigcast.app import browser_host

        note = browser_host.media_note(text)
        if note is None:
            if level >= logging.ERROR:
                log.info("browser source %s: the page says: %s", source_id, browser_host.console_words(text))
            return
        with self._lock:
            if self._notes.get(source_id) == note[0]:
                return
            self._notes[source_id] = note[0]
        log.warning("browser source %s: %s (%s)", source_id, note[0].lower(), note[1] or "no file named")

    def use_card(self, luid: tuple[int, int] | None) -> None:
        """The native engine draws on this card (None: no engine): pages are drawn on it from now on. A helper
        already running without it starts again (in the background) with the same pages."""
        with self._lock:
            luid = tuple(luid) if luid is not None else None
            if luid == self.card:
                return
            self.card = luid
            proc = self.proc
            if luid is None or proc is None or proc.poll() is not None or self._started_card == luid:
                return
            self.proc = None  # its pipe reader sees it isn't the helper any more and doesn't start it again
            for slot in self._frames.values():
                slot.close()
            self._frames.clear()

        def again() -> None:
            self._quit(proc)  # first: two helpers can't share the saved profile
            with self._lock:
                if not self._wanted or self._shut or not self._ensure():
                    return
                for source_id, settings in list(self._wanted.items()):
                    self._send(self._open_message(source_id, settings))
                    if self._paused.get(source_id):
                        self._send({"op": "pause", "id": source_id, "paused": True})

        log.info("browser helper: starting again to draw pages on the engine's card")
        threading.Thread(target=again, name="sprigcast-browser-card", daemon=True).start()

    def _set_sound(self, source_id: str, on: bool) -> None:
        if not on:
            self._sounds.pop(source_id, None)
            return
        from sprigcast.app.page_sound import PageSound

        self._sounds[source_id] = PageSound()

    def _linger(self) -> None:
        """Called on every close: once no page is left for LINGER_S, the helper ends."""
        with self._lock:
            if self._wanted:
                self._empty_since = None
                return
            self._empty_since = self._empty_since or time.monotonic()
            if self._linger_timer is not None and self._linger_timer.is_alive():
                return  # one waiting thread at a time (bloom switches close and open pages often)
            self._linger_timer = threading.Timer(LINGER_S + 0.1, self._end_if_idle)
            self._linger_timer.daemon = True
            self._linger_timer.start()

    def _end_if_idle(self) -> None:
        with self._lock:
            self._linger_timer = None
            if self._wanted or self._empty_since is None:
                return
            left = LINGER_S - (time.monotonic() - self._empty_since)
            if left > 0:  # a page opened and closed again meanwhile: wait the rest
                self._linger_timer = threading.Timer(left + 0.1, self._end_if_idle)
                self._linger_timer.daemon = True
                self._linger_timer.start()
                return
            proc, self.proc = self.proc, None
            self._empty_since = None
            if proc is not None and time.monotonic() - self._started_at >= QUICK_END_S:
                # It ran well and ends because no page is open: an earlier quick end no longer counts toward
                # turning the sandbox off (Dew, build 18: two crashes 15 min apart, with good runs between, did).
                self._quick_ends = 0
        if proc is not None:
            log.info("browser helper ended (no pages for %.0f s)", LINGER_S)
            self._quit(proc)

    def _quit(self, proc: subprocess.Popen) -> None:
        try:
            proc.stdin.write(b'{"op": "quit"}\n')
            proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)

    # sources/browser.Host --------------------------------------------------------------------

    def open(self, source_id: str, settings: dict[str, Any]) -> None:
        with self._lock:
            self._wanted[source_id] = dict(settings)
            self._empty_since = None
            if not self._ensure():
                return
        self._send(self._open_message(source_id, settings))

    def _open_message(self, source_id: str, settings: dict[str, Any]) -> dict:
        from sprigcast.app import cef_pages

        # "page": all SprigCastPages goes by
        return {"op": "open", "id": source_id, "settings": dict(settings), "page": cef_pages.page_spec(settings)}

    def eval(self, source_id: str, code: str, timeout: float = 5.0) -> tuple[bool, Any]:
        """Run `code` in the page and wait for its value (JSON-able; a promise is waited for): (False, None) when
        the page isn't open or it took longer than `timeout`."""
        if source_id not in self._wanted:
            return False, None
        with self._lock:
            self._asks += 1
            ask = self._asks
            answered = self._answers[ask] = (threading.Event(), [False, b""])
        self._send({"op": "eval", "id": source_id, "ask": ask, "code": code})
        try:
            if not answered[0].wait(timeout):
                return False, None
        finally:
            with self._lock:
                self._answers.pop(ask, None)
        from sprigcast.app import cef_pages

        return cef_pages.result_value(*answered[1])

    def close(self, source_id: str) -> None:
        with self._lock:
            self._wanted.pop(source_id, None)
            self._paused.pop(source_id, None)
            self._sounds.pop(source_id, None)
            self._notes.pop(source_id, None)
            self._healed.pop(source_id, None)
            self._cursors.pop(source_id, None)
            slot = self._frames.pop(source_id, None)
        if slot is not None:
            slot.close()
        self._send({"op": "close", "id": source_id})
        self._linger()

    def pause(self, source_id: str, paused: bool) -> None:
        self._paused[source_id] = bool(paused)
        self._send({"op": "pause", "id": source_id, "paused": bool(paused)})

    def shared_name(self, source_id: str) -> str | None:
        """The shared memory block a page's pictures are in (the native engine reads them there itself)."""
        slot = self._frames.get(source_id)
        return slot.shm.name if slot is not None and slot.buf is not None else None

    def painted(self, source_id: str) -> bool:
        """The page drew a picture since this was last asked (without taking it)."""
        slot = self._frames.get(source_id)
        try:
            return slot is not None and slot.painted()
        except (TypeError, ValueError):  # closed just now
            return False

    def take(self, source_id: str) -> np.ndarray | None:
        slot = self._frames.get(source_id)
        if slot is None:
            return None
        try:
            return slot.read()
        except (TypeError, ValueError):  # closed just now
            return None

    def read_audio(self, source_id: str, n: int) -> np.ndarray | None:
        sound = self._sounds.get(source_id)
        if sound is None or sound.on_desktop_reason:
            return None
        return sound.read(n)

    def page_sound(self, source_id: str):
        """The page's app/page_sound.py PageSound, which can feed the engine's mixer itself."""
        return self._sounds.get(source_id)

    def sound_note(self, source_id: str) -> str:
        sound = self._sounds.get(source_id)
        return "plays on desktop audio" if sound is not None and sound.on_desktop_reason else ""

    def page_note(self, source_id: str) -> str:
        """What the page said is wrong (a video that can't play), for the source's status; first, a helper that
        ends at start 3 times in a row (Maple, build 15: 146 crashes in 4 min with "Ready to go live" showing)."""
        proc = self.proc
        running_well = proc is not None and proc.poll() is None and time.monotonic() - self._started_at > QUICK_END_S
        if self._quick_ends >= 3 and not running_well:
            return HELPER_DOWN
        note = self._notes.get(source_id, "")
        if note:
            return note
        healed = getattr(self, "_healed", {}).get(source_id)
        if healed is not None and time.monotonic() - healed[0] < HEALED_SHOWN_S:
            return f"{HEALED}: {healed[1]}"
        return ""

    def reload(self, source_id: str) -> None:
        self._send({"op": "reload", "id": source_id})

    def input(self, source_id: str, event: dict[str, Any]) -> None:
        """A click, key or scroll for a CEF page from a window showing it (app/cef_view.py)."""
        if source_id in self._wanted:
            self._send({"op": "input", "id": source_id, **event})

    def cursor_of(self, source_id: str) -> int:
        return self._cursors.get(source_id, 0)

    def interact(self, source_id: str, settings: dict[str, Any], title: str, parent=None):
        """The page on screen to click in, in SprigCast's own window (app/cef_view.py): the same page the stream
        shows."""
        if source_id not in self._wanted:
            self.open(source_id, settings)
        elif not self._ensure():
            return None
        from sprigcast.app.cef_view import CefInteractWindow

        window = self._interacting.get(source_id)
        if window is None:
            window = self._interacting[source_id] = CefInteractWindow(self, source_id, title, parent)
            spec = self._open_message(source_id, settings)["page"]
            window.size_to(spec["width"], spec["height"])
        window.show()
        window.raise_()
        window.activateWindow()
        return window

    # What pages see in window.sprigcast ------------------------------------------------------

    def _check_state(self) -> None:
        if self._wanted and time.monotonic() - getattr(self, "_memory_at", time.monotonic()) >= PAGE_MEMORY_EVERY_S:
            self._memory_at = time.monotonic()
            threading.Thread(target=self._log_page_memory, name="sprigcast-page-memory", daemon=True).start()
        elif not hasattr(self, "_memory_at"):
            self._memory_at = time.monotonic()
        if not self._wanted or self.state_of is None:
            return
        try:
            now = self.state_of()
        except Exception:  # noqa: BLE001
            log.debug("page state", exc_info=True)
            return
        if now != self._state:
            self._state = now
            self._send({"op": "state", "state": now})

    def _log_page_memory(self) -> None:
        """One line: each open page's script memory (Chromium's own figure) and its change since the last line, the
        biggest first. Page memory climbed ~7 MB/h on the PC with the same pages and the log couldn't say which
        (Dew, build 19)."""
        before = getattr(self, "_page_memory", {})
        now: dict[str, float] = {}
        for source_id in list(self._wanted):
            ok, used = self.eval(source_id, "performance.memory ? performance.memory.usedJSHeapSize : -1", 3.0)
            if ok and isinstance(used, (int, float)) and used >= 0:
                now[source_id] = used / 1e6
        self._page_memory = now
        if not now:
            return
        parts = []
        for source_id, mb in sorted(now.items(), key=lambda item: -item[1]):
            change = f" ({mb - before[source_id]:+.0f})" if source_id in before else ""
            parts.append(f"{source_id} {mb:.0f} MB{change}")
        log.info("page script memory: %s", ", ".join(parts))

    def shutdown(self) -> None:
        with self._lock:
            self._shut = True
            proc, self.proc = self.proc, None
            for slot in self._frames.values():
                slot.close()
            self._frames.clear()
            self._wanted.clear()
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        if self._linger_timer is not None:
            self._linger_timer.cancel()
        if proc is not None:
            self._quit(proc)
        from sprigcast.sources import browser

        browser.set_host(None)


# The helper process -----------------------------------------------------------------------------


class _PipeLog(logging.Handler):
    def __init__(self, emit):
        super().__init__(logging.INFO)
        self._emit = emit

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._emit({"kind": "log", "level": record.levelno, "text": record.getMessage()})
        except Exception:  # noqa: BLE001
            pass


def leave(out, out_lock: threading.Lock) -> None:
    """A helper's way out once its window loop ended: what it said is flushed, then the process ends at once.
    Python's own shutdown aborted (code -6, "_enter_buffered_busy" in Py_FinalizeEx, Maple's Mac, 0.6 build 5):
    the daemon thread reading SprigCast's messages still held stdin's lock, and Python gives up on a lock it
    can't take at exit. Everything worth closing was closed before this."""
    for handler in logging.getLogger().handlers:
        try:
            handler.flush()
        except Exception:  # noqa: BLE001
            pass
    if out_lock.acquire(timeout=1.0):  # not mid-message from another thread
        try:
            out.flush()
        except (OSError, ValueError):
            pass
    try:
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    os._exit(0)
