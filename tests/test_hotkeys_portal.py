"""Wayland global hotkeys through the desktop's Global Shortcuts portal (app/hotkeys_portal.py)."""

from __future__ import annotations

import sys

import pytest

from sprigcast.app import hotkeys, hotkeys_portal


@pytest.fixture(autouse=True)
def _portal_not_known_yet(monkeypatch):
    monkeypatch.setattr(hotkeys_portal, "_found", None)


def test_combos_in_the_shortcuts_spec_words():
    assert hotkeys_portal.trigger("Ctrl+Alt+F5") == "CTRL+ALT+F5"
    assert hotkeys_portal.trigger("Meta+Shift+A") == "LOGO+SHIFT+a"
    assert hotkeys_portal.trigger("PgUp") == "Prior"
    assert hotkeys_portal.trigger("Ctrl+Shift") is None  # modifiers alone
    assert hotkeys_portal.shortcut_id("Ctrl+Alt+F5") == "sprigcast-ctrl-alt-f5"


class _NoPortal:
    unique_name = ":1.42"

    def send_and_get_reply(self, *_a, **_k):
        raise RuntimeError("org.freedesktop.DBus.Error.UnknownInterface")

    def close(self):
        self.closed = True


def test_a_desktop_without_the_portal_is_turned_down():
    """GNOME 46 (Ubuntu 24.04) has no Global Shortcuts portal: the window's shortcuts are used instead."""
    conn = _NoPortal()
    with pytest.raises(RuntimeError, match="no global shortcuts portal"):
        hotkeys_portal.Grabber({"F5": (lambda: None, None)}, connect=lambda: conn)
    assert conn.closed


def test_presses_and_let_gos_reach_the_caller_once():
    seen = []
    grabber = hotkeys_portal.Grabber.__new__(hotkeys_portal.Grabber)
    grabber._calls = {"sprigcast-f5": (lambda: seen.append("down"), lambda: seen.append("up"))}
    grabber._down = set()
    for member in ("Activated", "Activated", "Deactivated"):
        grabber._handle(member, "sprigcast-f5")
    grabber._handle("Activated", "someone-else")
    assert seen == ["down", "up"]


def test_wayland_asks_the_portal_and_keeps_window_shortcuts(monkeypatch):
    made = {}

    class Fake:
        also_window = True

        def __init__(self, bindings, names=None):
            made["names"] = names
            self.grabbed = list(bindings)

        def stop(self):
            pass

    from sprigcast.app import hotkeys_x11
    from sprigcast.sources import wayland_screen

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(hotkeys_x11, "supported", lambda environ=None: False)
    monkeypatch.setattr(wayland_screen, "session", lambda environ=None: True)
    monkeypatch.setattr(hotkeys_portal, "Grabber", Fake)
    grabber = hotkeys.native_grabber({"F5": (lambda: None, None)}, {"F5": "SprigCast: record"})
    assert isinstance(grabber, Fake) and made["names"] == {"F5": "SprigCast: record"}


def test_one_press_heard_both_ways_counts_once():
    from PySide6.QtWidgets import QApplication, QWidget

    _app = QApplication.instance() or QApplication([])
    window = QWidget()
    keys = hotkeys.Hotkeys(window)
    fired = []
    keys.triggered.connect(fired.append)
    keys._fire("record", "global")
    keys._fire("record", "window")  # the same press through the window's shortcut
    assert fired == ["record"]


class _FakeShortcutsPortal:
    """Answers like the desktop's Global Shortcuts portal: each request's Response, then the presses."""

    unique_name = ":1.42"
    session = "/org/freedesktop/portal/desktop/session/1_42/s"

    def __init__(self):
        self.queues = []
        self.calls = []
        self.bound = __import__("threading").Event()

    def filter(self, rule):
        import contextlib
        from collections import deque

        @contextlib.contextmanager
        def held():
            queue = deque()
            self.queues.append(queue)
            try:
                yield queue
            finally:
                self.queues[:] = [q for q in self.queues if q is not queue]

        return held()

    def recv_until_filtered(self, queue, timeout=None):
        import time

        end = time.monotonic() + (timeout or 0)
        while not queue:
            if time.monotonic() >= end:
                raise TimeoutError
            time.sleep(0.01)
        return queue.popleft()

    def send_and_get_reply(self, msg, timeout=None):
        from jeepney import HeaderFields, new_method_return

        member = msg.header.fields[HeaderFields.member]
        self.calls.append((member, msg.body))
        if member == "Get":
            return new_method_return(msg, "v", (("u", 1),))
        if member in ("AddMatch", "Close"):
            return new_method_return(msg)
        if member == "Register":
            raise RuntimeError("org.freedesktop.DBus.Error.UnknownInterface")
        given = [(sid, {"trigger_description": ("s", "Ctrl+Alt+F5")}) for sid, _p in msg.body[1]] \
            if member == "BindShortcuts" else []
        results = {"CreateSession": {"session_handle": ("s", self.session)},
                   "BindShortcuts": {"shortcuts": ("a(sa{sv})", given)}}[member]
        self.queues[-1].append(type("Signal", (), {"body": (0, results)})())
        if member == "BindShortcuts":
            self.bound.set()
        return new_method_return(msg, "o", ("/org/freedesktop/portal/desktop/request/1_42/t",))

    def press(self, member, sid, session=None):
        from jeepney import HeaderFields

        header = type("Header", (), {"fields": {HeaderFields.member: member}})()
        self.queues[0].append(type("Signal", (), {"header": header, "body": (session or self.session, sid, 0, {})})())

    def close(self):
        pass


def test_the_portal_binds_and_hands_on_presses():
    import time

    portal = _FakeShortcutsPortal()
    seen = []
    grabber = hotkeys_portal.Grabber({"Ctrl+Alt+F5": (lambda: seen.append("down"), lambda: seen.append("up"))},
                                     {"Ctrl+Alt+F5": "SprigCast: record"}, connect=lambda: portal)
    try:
        assert portal.bound.wait(5)
        bind = next(body for member, body in portal.calls if member == "BindShortcuts")
        assert bind[1] == [("sprigcast-ctrl-alt-f5", {"description": ("s", "SprigCast: record"),
                                                     "preferred_trigger": ("s", "CTRL+ALT+F5")})]
        time.sleep(0.1)
        portal.press("Activated", "sprigcast-ctrl-alt-f5")
        portal.press("Activated", "sprigcast-ctrl-alt-f5", session="/another/session")
        portal.press("Deactivated", "sprigcast-ctrl-alt-f5")
        deadline = time.monotonic() + 5
        while len(seen) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert seen == ["down", "up"]
        assert grabber.grabbed == ["Ctrl+Alt+F5"]
    finally:
        grabber.stop()
    assert any(member == "Close" for member, _b in portal.calls)


def test_the_hotkeys_window_says_when_they_only_work_while_focused(monkeypatch):
    """(Rowan, accurate words) Ubuntu 24.04's GNOME has no shortcuts portal: no "they work in games too" there."""
    from sprigcast.app import hotkeys_x11
    from sprigcast.sources import wayland_screen

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(hotkeys_x11, "supported", lambda environ=None: False)
    monkeypatch.setattr(wayland_screen, "session", lambda environ=None: True)
    monkeypatch.setattr(hotkeys_portal, "Grabber", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no portal")))
    assert not hotkeys.heard_everywhere()
    monkeypatch.setattr(hotkeys_portal, "_found", True)
    assert hotkeys.heard_everywhere()
    monkeypatch.setattr(hotkeys_x11, "supported", lambda environ=None: True)  # X11 grabs keys itself
    monkeypatch.setattr(hotkeys_portal, "_found", False)
    assert hotkeys.heard_everywhere()


def test_asking_whether_the_portal_is_there_binds_nothing():
    portal = _FakeShortcutsPortal()
    assert hotkeys_portal.available(connect=lambda: portal)
    assert [member for member, _b in portal.calls] == ["Register", "Get"]
