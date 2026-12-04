"""app/mac_crash.py: macOS's own crash report, read into the few lines a report needs."""
from __future__ import annotations

import json
import os
import time

from sprigcast.app import mac_crash


def _ips(path, proc="SprigCast", where="/Applications/SprigCast.app/Contents/MacOS/SprigCast", age=0):
    head = {"app_name": proc, "timestamp": "2026-12-03 22:45:31.40 -0600", "bug_type": "309"}
    body = {
        "procName": proc, "procPath": where, "captureTime": "2026-12-03 22:45:31.4021 -0600",
        "crashReporterKey": "SECRET-KEY", "faultingThread": 0,
        "exception": {"type": "EXC_BAD_ACCESS", "signal": "SIGSEGV", "subtype": "KERN_INVALID_ADDRESS at 0x10"},
        "usedImages": [{"name": "QtGui", "path": "/Users/someone/x/QtGui"}, {"name": "AppKit"}],
        "threads": [{"triggered": True, "queue": "com.apple.main-thread", "frames": [
            {"imageIndex": 0, "symbol": "QRhiMetal::endFrame()", "symbolLocation": 52, "imageOffset": 4096},
            {"imageIndex": 1, "imageOffset": 255}]}],
    }
    path.write_text(json.dumps(head) + "\n" + json.dumps(body), "utf-8")
    if age:
        old = time.time() - age
        os.utime(path, (old, old))
    return path


def test_the_crashing_threads_native_stack_and_nothing_else(tmp_path):
    path = _ips(tmp_path / "SprigCast-2026-12-03-224531.ips")
    lines = mac_crash.summary(path)
    text = "\n".join(lines)
    assert "Exception: EXC_BAD_ACCESS SIGSEGV (KERN_INVALID_ADDRESS at 0x10)" in text
    assert "Crashed thread 0 (com.apple.main-thread):" in text
    assert "QtGui  QRhiMetal::endFrame() + 52" in text and "AppKit  + 0xff" in text
    assert "SECRET-KEY" not in text and "/Users/" not in text


def test_the_newest_of_sprigcasts_own_is_picked(tmp_path):
    _ips(tmp_path / "SprigCast-old.ips", age=3600)
    new = _ips(tmp_path / "python3.12-new.ips", proc="python3.12",
               where="/Applications/SprigCast.app/Contents/Resources/python/bin/python3.12")
    _ips(tmp_path / "python3.12-other.ips", proc="python3.12", where="/usr/local/bin/python3.12")
    (tmp_path / "Safari-x.ips").write_text("{}\n{}", "utf-8")
    assert mac_crash.newest(time.time() - 7200, tmp_path) == new
    assert mac_crash.newest(time.time() + 60, tmp_path) is None


def test_a_broken_file_gives_nothing(tmp_path):
    bad = tmp_path / "SprigCast-bad.ips"
    bad.write_text("not json", "utf-8")
    assert mac_crash.summary(bad) == [] and mac_crash.newest(0, tmp_path) is None
