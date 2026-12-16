"""Report SC-YKNQEC (2026-12-16): Windows ending the session ended the page helper, and SprigCast kept restarting it
(each start failed with 0xC000026B) until Windows ended SprigCast too; the next start called it a crash."""
import json
import os

from sprigcast.app import crash_report
from sprigcast.core import windows_session


def test_the_exit_codes_windows_ends_programs_with(monkeypatch):
    monkeypatch.setattr(windows_session, "_test_windows", True)
    monkeypatch.setattr(windows_session, "shutting_down", lambda: False)
    assert windows_session.ending(1073807364)  # 0x40010004, the helper ended by Windows
    assert windows_session.ending(3221226091)  # 0xC000026B, no new program while the session ends
    assert windows_session.ending(-1073741205)  # the same, as a signed number
    assert not windows_session.ending(1) and not windows_session.ending(None)
    monkeypatch.setattr(windows_session, "shutting_down", lambda: True)
    assert windows_session.ending(1)  # any end while Windows says it's shutting down


def test_off_windows_codes_mean_nothing(monkeypatch):
    monkeypatch.setattr(windows_session, "_test_windows", False)
    monkeypatch.setattr(windows_session.sys, "platform", "linux")
    assert not windows_session.ending(1073807364)


def test_notice_runs_once_and_the_next_start_isnt_a_crash(tmp_path, monkeypatch):
    monkeypatch.setattr(windows_session, "_noticed", False)
    monkeypatch.setattr(windows_session, "_on_ending", [])
    ran = []
    windows_session.on_ending(lambda: crash_report.session_ending(tmp_path))
    windows_session.on_ending(lambda: ran.append(1))
    assert crash_report.check(tmp_path, None, events=lambda: "") is None  # this run marked as running
    assert windows_session.notice("page helper ended, code 0x40010004")
    assert not windows_session.notice("again") and ran == [1]
    mark = json.loads((tmp_path / crash_report.MARK).read_text(encoding="utf-8"))
    assert mark["session_end"] and mark["pid"] == os.getpid()
    mark["pid"] = os.getpid() + 1  # the next start (another process)
    (tmp_path / crash_report.MARK).write_text(json.dumps(mark), encoding="utf-8")
    assert crash_report.check(tmp_path, None, events=lambda: "") is None  # no "closed unexpectedly"
