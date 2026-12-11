"""Display and Window Capture on Wayland (user 2026-12-01: build what Mac and Linux are missing). The desktop's
screen-sharing portal asks which screen or window to share; SprigCastPipeWire reads the PipeWire stream it hands
over. A stand-in portal (D-Bus answers) and a stand-in helper (the same lines and shared file) check SprigCast's
side; the helper itself was checked against a live PipeWire stream when it was written."""

from __future__ import annotations

import collections
import contextlib
import os
import sys
import textwrap
import threading
import time

import pytest

from sprigcast.core import systems
from sprigcast.sources import wayland_screen, x11_enum

REAL_HAS = systems.has  # taken when the file loads: conftest offers everything during each test

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Wayland is Linux's")


def test_wayland_desktops_are_told_apart():
    assert wayland_screen.session({"WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/run/user/1000"})
    assert wayland_screen.session({"XDG_SESSION_TYPE": "wayland", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/x"})
    assert not wayland_screen.session({"XDG_SESSION_TYPE": "x11", "DISPLAY": ":0"})
    assert not wayland_screen.session({"WAYLAND_DISPLAY": "wayland-0"})  # no session bus to ask on


def test_the_kept_pick_is_per_leaf_and_left_once_the_leaf_asks_again(tmp_path):
    path = tmp_path / "screen-share.json"
    assert wayland_screen.restore_token("display-1", 0, path) == ""
    wayland_screen.keep_token("display-1", 0, "abc", path)
    wayland_screen.keep_token("window-2", 3, "xyz", path)
    assert wayland_screen.restore_token("display-1", 0, path) == "abc"
    assert wayland_screen.restore_token("window-2", 3, path) == "xyz"
    assert wayland_screen.restore_token("display-1", 1, path) == ""  # double-clicked: the system asks again
    wayland_screen.keep_token("display-1", 0, "", path)
    assert wayland_screen.restore_token("display-1", 0, path) == ""
    assert wayland_screen.restore_token("window-2", 3, path) == "xyz"


# A stand-in for the portal on the session bus: answers each call, and each request's Response signal.

class FakePortal:
    unique_name = ":1.42"

    def __init__(self, answer=0, version=5, cursors=7, token="new-token"):
        from jeepney import FileDescriptor

        self.answer, self.version, self.cursors, self.token = answer, version, cursors, token
        self.calls: list[tuple[str, tuple]] = []
        self._queue: collections.deque | None = None
        self.read_end, self.write_end = os.pipe()
        self._fd = FileDescriptor(self.write_end)
        self.closed = False
        self.sent = []

    @contextlib.contextmanager
    def filter(self, rule):
        self._queue = collections.deque()
        yield self._queue
        self._queue = None

    def recv_until_filtered(self, queue, timeout=None):
        if not queue:
            raise TimeoutError
        return queue.popleft()

    def send(self, msg):
        self.sent.append(msg.header.fields.get(__import__("jeepney").HeaderFields.member))

    def send_and_get_reply(self, msg, timeout=None):
        from jeepney import HeaderFields, new_method_return

        member = msg.header.fields[HeaderFields.member]
        body = msg.body
        self.calls.append((member, body))
        if member == "Get":
            name = body[1]
            value = {"version": ("u", self.version), "AvailableCursorModes": ("u", self.cursors)}[name]
            return new_method_return(msg, "v", (value,))
        if member == "AddMatch":
            return new_method_return(msg)
        if member == "OpenPipeWireRemote":
            return new_method_return(msg, "h", (self._fd,))
        results = {
            "CreateSession": {"session_handle": ("s", "/org/freedesktop/portal/desktop/session/1_42/s")},
            "SelectSources": {},
            "Start": {"streams": ("a(ua{sv})", [(57, {"size": ("(ii)", (1920, 1080))})]),
                      "restore_token": ("s", self.token)},
        }[member]
        code = self.answer if member == "Start" else 0
        self._queue.append(type("Signal", (), {"body": (code, results)})())
        return new_method_return(msg, "o", ("/org/freedesktop/portal/desktop/request/1_42/t",))

    def close(self):
        self.closed = True


def _options(portal, member):
    return next(body for name, body in portal.calls if name == member)[-1]


def test_the_portal_is_asked_for_a_window_and_hands_over_the_stream():
    portal = FakePortal()
    share = wayland_screen.Share(wayland_screen.WINDOW, cursor=True, token="old-token", connect=lambda: portal)
    fd, node = share.open()
    try:
        assert node == 57 and share.size == (1920, 1080) and share.new_token == "new-token"
        os.write(fd, b"!")  # the very connection the portal opened
        assert os.read(portal.read_end, 1) == b"!"
        chosen = _options(portal, "SelectSources")
        assert chosen["types"] == ("u", wayland_screen.WINDOW) and chosen["multiple"] == ("b", False)
        assert chosen["cursor_mode"] == ("u", wayland_screen.CURSOR_EMBEDDED)
        assert chosen["persist_mode"] == ("u", wayland_screen.PERSIST_UNTIL_REVOKED)
        assert chosen["restore_token"] == ("s", "old-token")
        assert [name for name, _ in portal.calls if name not in ("Get", "AddMatch")] == [
            "CreateSession", "SelectSources", "Start", "OpenPipeWireRemote"]
    finally:
        os.close(fd)
        share.close()
    assert portal.closed and "Close" in portal.sent


def test_an_older_portal_is_asked_without_what_it_doesnt_know():
    portal = FakePortal(version=3, cursors=1)  # no persist_mode before version 4; only a hidden pointer offered
    share = wayland_screen.Share(wayland_screen.MONITOR, cursor=True, token="old", connect=lambda: portal)
    fd, _node = share.open()
    os.close(fd)
    share.close()
    chosen = _options(portal, "SelectSources")
    assert "persist_mode" not in chosen and "restore_token" not in chosen and "cursor_mode" not in chosen


def test_a_closed_question_is_canceled():
    portal = FakePortal(answer=1)
    share = wayland_screen.Share(wayland_screen.MONITOR, cursor=False, connect=lambda: portal)
    with pytest.raises(wayland_screen.Cancelled):
        share.open()
    share.close()


def test_stopping_while_the_share_question_is_open_takes_it_back():
    """Row 202 (Ubuntu test PC, build 33): GNOME's portal crashed after SprigCast quit with its share question still
    up. Stopping now closes the open request first, then the session."""
    import threading

    class Unanswered(FakePortal):
        def send_and_get_reply(self, msg, timeout=None):
            from jeepney import HeaderFields

            reply = super().send_and_get_reply(msg, timeout)
            if msg.header.fields[HeaderFields.member] == "Start":
                self._queue.clear()  # the question stays open
                stop.set()  # and SprigCast quits meanwhile
            return reply

    stop = threading.Event()
    portal = Unanswered()
    share = wayland_screen.Share(wayland_screen.MONITOR, cursor=False, connect=lambda: portal)
    with pytest.raises(wayland_screen.Cancelled):
        share.open(stop)
    share.close()
    assert portal.sent == ["Close", "Close"]  # the request, then the session


# A stand-in for SprigCastPipeWire: the same lines and shared file, a new file when the size grows.

FAKE = textwrap.dedent('''
    import mmap, os, sys, tempfile, time
    args = sys.argv[1:]
    if args == ["--check"]:
        print("ok 1.0.5"); sys.exit(0)
    if args[args.index("--node") + 1] == "404":
        print("the screen was taken away", file=sys.stderr); sys.exit(4)
    os.write(int(args[args.index("--fd") + 1]), b"?")  # the portal's connection came through
    def share(w, h, stride, first):
        slot = stride * h
        fd, path = tempfile.mkstemp()
        os.ftruncate(fd, slot * 3)
        shared = mmap.mmap(fd, slot * 3)
        print(f"shm {path} {slot} 3", flush=True)
        for n in range(3):
            for row in range(h):
                for col in range(w):
                    at = n * slot + row * stride + col * 4
                    shared[at:at + 4] = bytes([first + n, row, col, 255])
            print(f"frame {n} {w} {h} {stride}", flush=True)
            time.sleep(0.05)
    share(6, 4, 32, 0)
    time.sleep(0.3)
    share(8, 6, 32, 10)  # the window grew
    sys.stdin.read()
''')


@pytest.fixture
def fake(tmp_path, monkeypatch):
    helper = tmp_path / "SprigCastPipeWire"
    helper.write_text(f"#!{sys.executable}\n" + FAKE)
    helper.chmod(0o755)
    monkeypatch.setenv(wayland_screen.ENV, str(helper))
    wayland_screen._works.clear()
    return helper


def _pictures(grab, until, seconds=5):
    seen = []
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not until(seen):
        got = grab.take()
        if got is not None:
            seen.append(got)
        time.sleep(0.01)
    return seen


def test_pictures_come_through_the_shared_file_and_a_new_size_too(fake):
    read_end, write_end = os.pipe()
    grab = wayland_screen.start_helper(write_end, 57)
    os.close(write_end)
    try:
        assert os.read(read_end, 1) == b"?"
        seen = _pictures(grab, lambda s: any(p.shape == (6, 8, 4) and p[0, 0, 0] == 12 for p in s))
        first = next(p for p in seen if p.shape == (4, 6, 4))
        assert first[2, 3].tolist()[1:] == [2, 3, 255]  # rows cut to the picture: no stride padding
        grown = seen[-1]
        assert grown.shape == (6, 8, 4) and grown[5, 7].tolist() == [12, 5, 7, 255]
        assert grab.take() is None  # nothing new since
    finally:
        grab.close()
        os.close(read_end)
    assert grab.exit_code() == 0


def test_a_share_taken_away_says_so(fake):
    read_end, write_end = os.pipe()
    grab = wayland_screen.start_helper(write_end, 404)
    os.close(write_end)
    deadline = time.monotonic() + 5
    while grab.alive and time.monotonic() < deadline:
        time.sleep(0.02)
    assert grab.exit_code() == 4 and grab.error == "the screen was taken away"
    grab.close()
    os.close(read_end)


# The leaf itself, on a Wayland desktop

@pytest.fixture
def wayland(monkeypatch, tmp_path, fake):
    monkeypatch.setattr(wayland_screen, "session", lambda environ=None: True)
    monkeypatch.setattr(x11_enum, "here", lambda: True)  # (conftest keeps capture tests on the Windows path)
    tokens = tmp_path / "tokens.json"
    monkeypatch.setattr(wayland_screen, "_tokens_file", lambda: tokens)
    return tokens


def _source(kind, settings=None):
    from sprigcast.sources.capture import DisplayCaptureSource, WindowCaptureSource

    cls = DisplayCaptureSource if kind == "display" else WindowCaptureSource
    return cls(f"{kind}-1", settings or {"cursor": True, "wayland": True})


def test_a_display_capture_shows_the_shared_screen_and_keeps_the_pick(wayland, monkeypatch):
    portals = []

    def connect():
        portals.append(FakePortal(token=f"token-{len(portals) + 1}"))
        return portals[-1]

    real = wayland_screen.Share
    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": real(kind, cursor, token, connect))
    source = _source("display")
    source.start()
    try:
        deadline = time.monotonic() + 5
        frame = None
        while frame is None and time.monotonic() < deadline:
            frame = source._frames.take()
            time.sleep(0.01)
        assert frame is not None and frame.shape[2] == 4
        assert source.status.startswith("capturing ")
        assert _options(portals[0], "SelectSources")["types"] == ("u", wayland_screen.MONITOR)
        assert "restore_token" not in _options(portals[0], "SelectSources")  # the first time, the system asks
        assert wayland_screen.restore_token("display-1", 0) == "token-1"
        source.update({**source.settings})  # nothing changed: no new question
        source.stop()
        source.start()  # a bloom switched back: the kept pick, no question
        deadline = time.monotonic() + 5
        # (until the second portal was asked to select, not only made: CI once read it in between)
        while time.monotonic() < deadline and not (
                len(portals) >= 2 and any(name == "SelectSources" for name, _body in portals[1].calls)):
            time.sleep(0.02)
        assert _options(portals[1], "SelectSources")["restore_token"] == ("s", "token-1")
    finally:
        source.stop()


def test_a_canceled_question_waits_until_the_leaf_asks_again(wayland, monkeypatch):
    answers = [1, 0]
    portals = []

    def connect():
        portals.append(FakePortal(answer=answers[min(len(portals), 1)]))
        return portals[-1]

    real = wayland_screen.Share
    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": real(kind, cursor, token, connect))
    source = _source("window")
    source.start()
    try:
        deadline = time.monotonic() + 5
        while source.status != wayland_screen.CANCELLED and time.monotonic() < deadline:
            time.sleep(0.02)
        assert source.status == wayland_screen.CANCELLED
        time.sleep(0.3)
        assert len(portals) == 1  # not asked again by itself
        assert _options(portals[0], "SelectSources")["types"] == ("u", wayland_screen.WINDOW)
        source.update({**source.settings, "pick": 1})  # double-click: Share another window
        deadline = time.monotonic() + 5
        while not source.status.startswith("capturing") and time.monotonic() < deadline:
            time.sleep(0.02)
        assert source.status.startswith("capturing") and len(portals) == 2
        assert wayland_screen.restore_token("window-1", 1) == "new-token"
    finally:
        source.stop()


def test_a_kept_pick_that_no_longer_works_is_dropped(wayland, monkeypatch):
    monkeypatch.setattr(wayland_screen, "REFUSED_AGAIN_SECONDS", 0.05)  # refused twice: asked once more first
    wayland_screen.keep_token("display-1", 0, "stale")
    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": _Refuse(token))
    source = _source("display")
    stop = threading.Event()
    said = source._grab_wayland({"wayland": wayland_screen.MONITOR}, stop)
    assert said == "the kept screen share didn't come back"
    assert wayland_screen.restore_token("display-1", 0) == ""


class _Refuse:
    def __init__(self, token):
        self.token = token
        self.new_token = ""

    def open(self, stop=None):
        raise wayland_screen.Cancelled("refused")

    def close(self):
        pass


def test_screen_capture_is_offered_on_wayland_only_with_the_helper(monkeypatch):
    monkeypatch.setattr(systems, "has", REAL_HAS)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(wayland_screen, "session", lambda environ=None: True)
    monkeypatch.setattr(wayland_screen, "helper_path", lambda: None)
    assert not systems.has("screen_capture")
    monkeypatch.setattr(wayland_screen, "helper_path", lambda: "/opt/SprigCast/SprigCastPipeWire")
    monkeypatch.setattr(wayland_screen, "helper_problem", lambda: "")
    assert systems.has("screen_capture")
    monkeypatch.setattr(wayland_screen, "helper_problem", lambda: "the screen-share helper can't start here")
    assert not systems.has("screen_capture")
    assert not systems.has("game_capture")


def test_the_download_has_the_helper_beside_the_launcher(tmp_path, monkeypatch):
    (tmp_path / "SprigCastPipeWire").write_text("")
    monkeypatch.delenv(wayland_screen.ENV, raising=False)
    monkeypatch.setenv("SPRIGCAST_LAUNCHER", str(tmp_path / "SprigCast"))
    assert wayland_screen.helper_path() == tmp_path / "SprigCastPipeWire"


def test_pictures_are_bgrx(wayland):
    assert _source("display").channel_order == "BGRX"
    assert _source("window").channel_order == "BGRX"


def test_a_helper_that_cant_start_here_hides_screen_capture(tmp_path, monkeypatch):
    """Built on Ubuntu 22.04: an older C library or PipeWire can't load it. Asked once, said plainly."""
    helper = tmp_path / "SprigCastPipeWire"
    helper.write_text("#!/bin/sh\necho \"version \\`GLIBC_2.34' not found\" >&2\nexit 1\n")
    helper.chmod(0o755)
    monkeypatch.setenv(wayland_screen.ENV, str(helper))
    wayland_screen._works.clear()
    assert "can't start here" in wayland_screen.helper_problem() and "GLIBC_2.34" in wayland_screen.helper_problem()
    monkeypatch.setattr(wayland_screen, "session", lambda environ=None: True)
    assert not wayland_screen.supported()
    monkeypatch.setattr(x11_enum, "here", lambda: True)
    source = _source("display")
    source._supervise_wayland(threading.Event())
    assert source.status.startswith("unavailable: the screen-share helper can't start here")
    wayland_screen._works.clear()


def test_the_helper_gets_the_desktops_own_libraries():
    env = wayland_screen.helper_env({"SPRIGCAST_LAUNCHER": "/opt/SprigCast/SprigCast",
                                     "LD_LIBRARY_PATH": "/opt/SprigCast/lib/va-fallback/va:/usr/local/lib"})
    assert env["LD_LIBRARY_PATH"] == "/usr/local/lib"
    env = wayland_screen.helper_env({"SPRIGCAST_LAUNCHER": "/opt/SprigCast/SprigCast",
                                     "LD_LIBRARY_PATH": "/opt/SprigCast/lib/va-fallback/drm"})
    assert "LD_LIBRARY_PATH" not in env


def test_a_share_with_no_kept_answer_is_held_while_hidden_and_asks_nothing_when_shown(wayland, monkeypatch):
    """"Remember" left off: a bloom switched away and back asked again each time, and GNOME's portal crashed 7 times
    in 50 switches (Ubuntu test PC, build 47). The portal session is held while hidden instead."""
    from jeepney import FileDescriptor

    portals = []

    def connect():
        portals.append(FakePortal(token=""))
        return portals[-1]

    real = wayland_screen.Share
    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": real(kind, cursor, token, connect))
    source = _source("display")

    def frame_comes():
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if source._frames.take() is not None:
                return True
            time.sleep(0.01)
        return False

    source.start()
    try:
        assert frame_comes()
        portal = portals[0]
        source.sleep()
        deadline = time.monotonic() + 5
        while source._held is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert source._held is not None and not portal.closed  # held, not ended
        portal.read_end, portal.write_end = os.pipe()  # the stream's fd, handed over again
        portal._fd = FileDescriptor(portal.write_end)
        source.wake()
        assert frame_comes()
        assert len(portals) == 1  # no new question
        assert [name for name, _ in portal.calls].count("OpenPipeWireRemote") == 2
        assert [name for name, _ in portal.calls].count("Start") == 1
    finally:
        source.stop()
    assert source._held is None and portals[0].closed  # taken out: the share ends


def test_a_kept_answer_still_ends_the_share_while_hidden(wayland, monkeypatch):
    portals = []

    def connect():
        portals.append(FakePortal(token="kept"))
        return portals[-1]

    real = wayland_screen.Share
    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": real(kind, cursor, token, connect))
    source = _source("display")
    source.start()
    try:
        deadline = time.monotonic() + 5
        while source._frames.take() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        source.sleep()
        deadline = time.monotonic() + 5
        while not portals[0].closed and time.monotonic() < deadline:
            time.sleep(0.01)
        assert portals[0].closed and source._held is None  # it comes back on its own with the kept answer
    finally:
        source.stop()


def test_a_share_asked_at_start_up_waits_for_sprigcasts_window(monkeypatch):
    """Asked before GNOME knew SprigCast's window, the question opened behind it on 2 of 4 starts (build 48)."""
    monkeypatch.setattr(wayland_screen, "PARENT_READY", threading.Event())
    monkeypatch.setattr(wayland_screen, "PARENT_WINDOW", "")
    monkeypatch.setenv("QT_QPA_PLATFORM", "xcb")
    threading.Timer(0.2, lambda: wayland_screen.set_parent("x11:4a00007")).start()
    started = time.monotonic()
    assert wayland_screen.wait_for_parent() == "x11:4a00007"
    assert 0.1 < time.monotonic() - started < 5
    monkeypatch.setattr(wayland_screen, "PARENT_READY", threading.Event())
    monkeypatch.setattr(wayland_screen, "PARENT_WINDOW", "")
    monkeypatch.setenv("QT_QPA_PLATFORM", "wayland")  # native Wayland: no parent comes, nothing waits
    started = time.monotonic()
    assert wayland_screen.wait_for_parent() == "" and time.monotonic() - started < 0.05
    monkeypatch.setenv("QT_QPA_PLATFORM", "xcb")
    stop = threading.Event()
    stop.set()
    assert wayland_screen.wait_for_parent(stop) == ""  # a leaf hidden meanwhile doesn't wait the full 10 s


def test_a_refused_question_is_asked_once_more_by_itself(wayland, monkeypatch):
    """GNOME's share helper crashed during quick bloom switches and the portal answered "refused" with no answer
    from the person (Ubuntu test PC, 0.6 test build 3): asked once more, then a note that says what happened."""
    monkeypatch.setattr(wayland_screen, "REFUSED_AGAIN_SECONDS", 0.05)
    answers = [2, 0]
    portals = []

    def connect():
        portals.append(FakePortal(answer=answers[min(len(portals), 1)]))
        return portals[-1]

    real = wayland_screen.Share
    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": real(kind, cursor, token, connect))
    source = _source("display")
    source.start()
    try:
        deadline = time.monotonic() + 5
        while not source.status.startswith("capturing") and time.monotonic() < deadline:
            time.sleep(0.02)
        assert source.status.startswith("capturing") and len(portals) == 2
    finally:
        source.stop()


def test_refused_twice_says_the_desktop_stopped_it(wayland, monkeypatch):
    monkeypatch.setattr(wayland_screen, "REFUSED_AGAIN_SECONDS", 0.05)
    made = []

    def refuse(kind, cursor, token=""):
        made.append(token)
        return _Refuse(token)

    monkeypatch.setattr(wayland_screen, "Share", refuse)
    source = _source("display")
    said = source._grab_wayland({"wayland": wayland_screen.MONITOR}, threading.Event())
    assert said == wayland_screen.REFUSED and len(made) == 2


def test_a_kept_pick_survives_one_refusal(wayland, monkeypatch):
    """GNOME's share helper crashed during quick switches and the kept answer was dropped, so the question came
    back (Ubuntu test PC, 0.6 test build 4): one refusal asks again with the kept pick first."""
    monkeypatch.setattr(wayland_screen, "REFUSED_AGAIN_SECONDS", 0.05)
    wayland_screen.keep_token("display-1", 0, "kept")
    tokens = []

    class Once(_Refuse):
        def open(self, stop=None):
            if len(tokens) == 1:
                raise wayland_screen.Cancelled("refused")
            raise RuntimeError("stop here")  # the second try got the kept pick; no portal needed past that

    def make(kind, cursor, token=""):
        tokens.append(token)
        return Once(token)

    monkeypatch.setattr(wayland_screen, "Share", make)
    source = _source("display")
    source._grab_wayland({"wayland": wayland_screen.MONITOR}, threading.Event())
    assert tokens == ["kept", "kept"]
    assert wayland_screen.restore_token("display-1", 0) == "kept"


def test_cancel_on_a_kept_pick_waits_for_the_leaf(wayland, monkeypatch):
    """The desktop asked again although a pick was kept (GNOME's helper had crashed) and the person pressed Cancel:
    the leaf waits for a double-click instead of asking again at once (Ubuntu test PC, 0.6 test build 5)."""
    wayland_screen.keep_token("display-1", 0, "kept")

    class Cancel(_Refuse):
        def open(self, stop=None):
            raise wayland_screen.Cancelled("canceled")

    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": Cancel(token))
    source = _source("display")
    said = source._grab_wayland({"wayland": wayland_screen.MONITOR}, threading.Event())
    assert said == wayland_screen.CANCELLED
    assert wayland_screen.restore_token("display-1", 0) == ""


def test_a_canceled_share_is_not_asked_again_after_a_bloom_switch(wayland, monkeypatch):
    """Canceled, then its bloom hidden and shown again: the question came back by itself 4 minutes later (Ubuntu
    test PC, 0.6 test build 9). It waits for the leaf to ask (double-click bumps "pick")."""
    asked = []

    class Cancel(_Refuse):
        def open(self, stop=None):
            asked.append(self)
            raise wayland_screen.Cancelled("canceled")

    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": Cancel(token))
    source = _source("display")

    def settles():
        deadline = time.monotonic() + 5
        while source.status != wayland_screen.CANCELLED and time.monotonic() < deadline:
            time.sleep(0.01)
        return source.status == wayland_screen.CANCELLED

    source.start()
    try:
        assert settles() and len(asked) == 1
        source.sleep()
        time.sleep(0.05)
        source.wake()
        assert settles()
        time.sleep(0.1)
        assert len(asked) == 1  # shown again: no new question
        source.update({**source.settings, "pick": int(source.settings.get("pick", 0) or 0) + 1})
        deadline = time.monotonic() + 5
        while len(asked) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(asked) == 2  # the leaf asked: asked again
    finally:
        source.stop()


def test_the_second_try_after_a_refusal_claims_no_open_question(wayland, monkeypatch):
    """After GNOME's share helper crashed, the note "your desktop is asking which screen" showed while no question
    was open (0.6 test build 9): the retry's status doesn't say a question is waiting."""
    monkeypatch.setattr(wayland_screen, "REFUSED_AGAIN_SECONDS", 0.01)
    seen = []
    source = _source("display")

    class Watch(_Refuse):
        def open(self, stop=None):
            seen.append(source.status)
            raise wayland_screen.Cancelled("refused")

    monkeypatch.setattr(wayland_screen, "Share", lambda kind, cursor, token="": Watch(token))
    source._grab_wayland({"wayland": wayland_screen.MONITOR}, threading.Event())
    assert "screen-share question" in seen[0] and "screen-share question" not in seen[1]
