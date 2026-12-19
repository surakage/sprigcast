"""SprigCast keeps the monitors and the computer awake while streaming or recording (core/awake.py)."""

from __future__ import annotations

from sprigcast.core import awake

HOLD = awake._hold_elsewhere  # taken when the file loads: conftest holds nothing during each test


def test_windows_is_told_only_on_a_change(monkeypatch):
    monkeypatch.setattr(awake.sys, "platform", "win32")
    told = []
    monkeypatch.setattr(awake, "_set", lambda flags: told.append(flags) or True)
    monkeypatch.setattr(awake, "_held", False)
    awake.hold(False)
    assert told == []
    awake.hold(True)
    awake.hold(True)
    assert told == [awake.ES_CONTINUOUS | awake.ES_DISPLAY_REQUIRED | awake.ES_SYSTEM_REQUIRED] and awake.held()
    awake.hold(False)
    assert told[1:] == [awake.ES_CONTINUOUS] and not awake.held()


def test_off_windows_it_does_nothing(monkeypatch):
    monkeypatch.setattr(awake.sys, "platform", "linux")
    assert awake._set(awake.ES_CONTINUOUS) is False


class _Proc:
    def __init__(self, args, **_kw):
        self.args, self.ended = args, False

    def terminate(self):
        self.ended = True

    def wait(self, timeout=None):
        return 0


class _Conn:
    closed = False

    def close(self):
        self.closed = True


def test_linux_holds_sleep_and_the_screen_saver_until_let_go(monkeypatch):
    """Dew row 160: the Linux log said "(not possible)"; systemd-inhibit and the screen saver hold it now."""
    monkeypatch.setattr(awake.sys, "platform", "linux")
    started, conn = [], _Conn()
    held = HOLD(popen=lambda a, **k: started.append(_Proc(a)) or started[-1],
                                 which=lambda name: f"/usr/bin/{name}", screensaver=lambda: conn)
    assert held == ["systemd-inhibit", "screen saver"]
    assert started[0].args[:3] == ["systemd-inhibit", "--what=idle:sleep", "--who=SprigCast"]
    assert str(awake.os.getpid()) in started[0].args[-1]  # ends with SprigCast, even if it's killed
    awake._let_go_elsewhere()
    assert started[0].ended and conn.closed and awake._others == []


def test_a_mac_holds_it_with_caffeinate_tied_to_sprigcast(monkeypatch):
    monkeypatch.setattr(awake.sys, "platform", "darwin")
    started = []
    held = HOLD(popen=lambda a, **k: started.append(_Proc(a)) or started[-1],
                                 which=lambda name: f"/usr/bin/{name}")
    assert held == ["caffeinate"] and started[0].args == ["caffeinate", "-d", "-i", "-w", str(awake.os.getpid())]
    awake._let_go_elsewhere()
    assert started[0].ended


def test_nothing_to_hold_with_says_so(monkeypatch, caplog):
    import logging

    monkeypatch.setattr(awake.sys, "platform", "linux")
    monkeypatch.setattr(awake, "_hold_elsewhere", lambda: [])
    monkeypatch.setattr(awake, "_held", False)
    with caplog.at_level(logging.INFO, logger=awake.log.name):
        awake.hold(True)
        awake.hold(False)
    assert "(not possible here)" in caplog.text and "Windows" not in caplog.text
