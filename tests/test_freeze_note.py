"""Everything stopped for good, Python's lock held and never let go: crash.log says where every thread was
(native/core/src/freeze_note.cpp, core/pacing.py note_freezes). The 24/7 Mac, 0.7 build 8, went silent at 11:34 on
2026-12-30 with nothing to say what held it."""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest
from test_native_media import player_lib  # noqa: F401 (builds or finds the engine's media library)

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="Mac and Linux")

SCRIPT = textwrap.dedent("""
    import ctypes, sys, threading, time
    from sprigcast.core import pacing

    def the_one_that_holds_everything(seconds):
        ctypes.PyDLL(None).sleep(seconds)  # PyDLL keeps Python's lock

    with open(sys.argv[1], "a") as f:
        assert pacing.note_freezes(f, seconds=2)
        pacing.watch_stalls()
        time.sleep(0.5)
        t = threading.Thread(target=the_one_that_holds_everything, args=(int(sys.argv[2]),))
        t.start()
        t.join()
        time.sleep(0.5)
    print("went on")
""")


def _run(tmp_path, held_s: int, **env) -> str:
    import os

    path = tmp_path / "crash.log"
    done = subprocess.run([sys.executable, "-c", SCRIPT, str(path), str(held_s)], capture_output=True, text=True,
                          timeout=60, env={**os.environ, **env})
    assert done.stdout.strip().endswith("went on"), done.stderr[-2000:]
    return path.read_text()


def test_a_freeze_is_noted_with_where_every_thread_was(player_lib, tmp_path):  # noqa: F811
    text = _run(tmp_path, 5)
    assert text.count("SprigCast is frozen: nothing ran for 2 s") == 1  # once for one freeze
    assert "in the_one_that_holds_everything" in text and "in run" in text  # the holder, and the stall watch waiting


def test_a_short_wait_is_not_a_freeze(player_lib, tmp_path):  # noqa: F811
    assert _run(tmp_path, 1) == ""


def test_the_switch_turns_it_off(monkeypatch, tmp_path):
    from sprigcast.core import pacing

    monkeypatch.setenv("SPRIGCAST_NO_FREEZE_NOTE", "1")
    with open(tmp_path / "crash.log", "a") as f:
        assert not pacing.note_freezes(f)


def test_a_freeze_note_is_not_read_as_a_crash():
    from datetime import datetime

    from sprigcast.app import crash_report

    text = crash_report.section_header(now=datetime(2026, 12, 30), version="0.7") + (
        "\nSprigCast is frozen: nothing ran for 60 s. Where each thread was:\n"
        'Thread 0x1 (most recent call first):\n  File "a.py", line 3 in hold\n')
    import os

    assert crash_report.read_crash_log(text, os.getpid()).cause == crash_report.Crash().cause
