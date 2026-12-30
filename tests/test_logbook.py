import logging
import os
from datetime import datetime

import pytest

pytest.importorskip("PySide6.QtCore")

from sprigcast.app import logbook  # noqa: E402


def test_setup_logs_to_todays_file_and_prunes_old_ones(tmp_path, monkeypatch):
    monkeypatch.setenv("SPRIGCAST_LOG_DIR", str(tmp_path))
    monkeypatch.setattr(logbook, "_crash_file", object())  # leave pytest's own faulthandler alone
    old = tmp_path / "sprigcast 2026-01-01.log"
    old.write_text("old")
    os.utime(old, (datetime(2026, 11, 14, 9, 0).timestamp() - 30 * 86400,) * 2)  # old by the day it runs as
    path = logbook.setup(datetime(2026, 11, 14, 9, 0))
    try:
        logging.getLogger("sprigcast.test").info("hello logbook")
        logbook._handler.flush()
        assert path.name == "sprigcast 2026-11-14.log"
        assert "hello logbook" in path.read_text(encoding="utf-8")
        assert not old.exists()
    finally:
        logging.getLogger().removeHandler(logbook._handler)
        logbook._handler.close()
        logbook._handler = None


def test_prune_keeps_the_chosen_days_and_only_logs_and_reports(tmp_path):
    now = datetime(2026, 11, 16, 9, 0)
    def made(name, days_ago):
        path = tmp_path / name
        path.write_text("x")
        stamp = now.timestamp() - days_ago * 86400
        os.utime(path, (stamp, stamp))
        return path
    old_log, old_report = made("sprigcast 2026-10-01.log", 46), made("stream 2026-10-01 20-00-00.txt", 46)
    week_log = made("sprigcast 2026-11-06.log", 10)
    crash, notes = made("crash.log", 46), made("my notes.txt", 46)
    assert logbook._prune(tmp_path, now, days=0) == 0  # Forever
    assert logbook._prune(tmp_path, now, days=14) == 2
    assert not old_log.exists() and not old_report.exists()
    assert week_log.exists() and crash.exists() and notes.exists()
    assert logbook._prune(tmp_path, now, days=7) == 1
    assert not week_log.exists()


class _Pilot:
    current_kbps = 5400


class _St:
    def __init__(self, name, key):
        self.name, self._key = name, key
        self.connected, self.status = True, "live"
        self.bytes_out = self.frames = self.dropped = 0
        self.out_width, self.out_height, self.fps, self.bitrate_kbps = 1920, 1080, 60, 6000
        self.codec, self.autopilot, self._direct = "h264_nvenc", _Pilot(), object()

    def redact(self, text):
        return text.replace(self._key, "****")

    def stats(self):
        return {"backlog_s": 0.1, "encode_ms": 2.5, "network_pct": 12.0}


class _Session:
    def __init__(self, streamers):
        self.streamers, self.shared = streamers, []


def test_stream_report_writes_setup_lines_every_5_s_and_the_summary(tmp_path):
    from sprigcast.core.events import Stats

    now = [100.0]
    st = _St("Twitch (horizontal) live_SECRET", "live_SECRET")
    report = logbook.StreamReport(_Session([("horizontal", st)]), folder=tmp_path, clock=lambda: now[0],
                                  now=datetime(2026, 11, 14, 21, 0, 0))
    for second in range(1, 12):
        now[0] = 100.0 + second
        st.bytes_out += 750_000  # 6000 kbps
        st.frames += 60
        report.tick(Stats(60.0, 3.2, 0))
    report.finish(["Twitch: 0 of 660 frames dropped (0.0%), averaged 6000 kbps (set 6000)."])
    report.wait_written()
    text = report.path.read_text(encoding="utf-8")
    assert report.path.name == "stream 2026-11-14 21-00-00.txt"
    assert "1920x1080 @ 60 fps, 6000 kbps auto-bitrate" in text
    assert "6000 / " in text and "auto-pilot 5400" in text and "render 60 fps" in text
    assert text.count("Twitch (horizontal)") >= 3  # setup + a line every 5 s
    assert "averaged 6000 kbps" in text and "Ended after" in text
    assert "SECRET" not in text


def test_a_link_that_says_connected_but_sends_nothing_isnt_called_live(tmp_path):
    """Owner, build 19: a dead TikTok link read "live, 0 kbps, network 0%" for the rest of the stream."""
    from sprigcast.core.events import Stats

    now = [100.0]
    st = _St("TikTok", "key")
    report = logbook.StreamReport(_Session([("horizontal", st)]), folder=tmp_path, clock=lambda: now[0],
                                  now=datetime(2026, 11, 14, 21, 0, 0))
    for second in range(1, 31):
        now[0] = 100.0 + second
        if second <= 10:
            st.bytes_out += 750_000
            st.frames += 60
        report.tick(Stats(60.0, 3.2, 0))
    report.finish([])
    report.wait_written()
    text = report.path.read_text(encoding="utf-8")
    assert "TikTok: live, " in text  # while it sent
    assert "TikTok: connected, but nothing sent for 10 s" in text and "nothing sent for 15 s" in text


def test_crash_notes_on_windows_read_only_the_crashing_threads_stack():
    """A handled COM exception (0x8001010d, UI Automation during a menu) made faulthandler read every running
    thread's stack on Windows; the render thread's changed under it and SprigCast died (2026-11-17 20:57)."""
    from sprigcast.app.logbook import crash_dumps_all_threads

    assert crash_dumps_all_threads("win32") is False
    assert crash_dumps_all_threads("linux") is True


def test_engine_lines_are_not_held_back_as_one_repeated_message(monkeypatch, caplog):
    """PC 2026-11-21: the engine's camera lines never reached the log. Every engine line was logged as the one
    message "engine: %s", and the log holds back a message written more than ten times a minute."""
    import logging

    from sprigcast import sprigcore
    from sprigcast.app.logbook import Floods

    lines = [f"20 media: line {i}".encode() for i in range(30)]

    class Lib:
        def sc_log_drain(self, buf, size):
            if not lines:
                return 0
            data = lines.pop(0) + b"\n"
            buf.raw = data + buf.raw[len(data):]
            return len(data)

    monkeypatch.setattr(sprigcore, "_lib", lambda: Lib())
    floods = Floods()
    with caplog.at_level(logging.INFO, logger=sprigcore.log.name):
        assert sprigcore.drain_log() == 30
    kept = [r for r in caplog.records if floods.filter(r)]
    assert len(kept) == 30 and kept[-1].getMessage() == "engine: media: line 29" and not kept[-1].args


def test_the_log_file_is_written_off_the_callers_thread(tmp_path):
    """Row 113: the render thread sat 7.3 s in the log file's flush on the user's MacBook."""
    import threading
    import time

    class Slow(logging.Handler):
        def __init__(self):
            super().__init__()
            self.lines, self.threads, self.gate = [], set(), threading.Event()

        def emit(self, record):
            self.gate.wait(5)  # a disk that doesn't answer
            self.threads.add(threading.current_thread().name)
            self.lines.append(self.format(record))

    slow = Slow()
    handler = logbook.OffThread(slow)
    log = logging.getLogger("sprigcast.test-offthread")
    log.propagate = False
    log.addHandler(handler)
    try:
        values = [1]
        started = time.monotonic()
        log.info("value %s", values)
        values.append(2)  # changed after: the line keeps what it said
        try:
            raise ValueError("boom")
        except ValueError:
            log.exception("failed")
        assert time.monotonic() - started < 0.5  # the caller never waited for the disk
        slow.gate.set()
        handler.flush()
        assert slow.lines[0] == "value [1]" and "ValueError: boom" in slow.lines[1]
        assert slow.threads == {"log-writer"}
    finally:
        log.removeHandler(handler)
        handler.close()


def test_a_line_never_waits_on_the_handlers_lock():
    """Row 183 (build 32): the window waited 2.8 s on the off-thread handler's lock at recording start."""
    import logging
    import threading

    from sprigcast.app.logbook import OffThread

    lines = []

    class Keep(logging.Handler):
        def emit(self, record):
            lines.append(record.getMessage())

    handler = OffThread(Keep())
    logger = logging.getLogger("sprigcast.test.lockless")
    logger.propagate = False
    logger.addHandler(handler)
    try:
        held = threading.Event()
        let_go = threading.Event()

        def hold():
            handler.acquire()  # someone holding the handler's lock as long as it likes
            held.set()
            let_go.wait(5)
            handler.release()

        threading.Thread(target=hold, daemon=True).start()
        held.wait(2)
        done = threading.Event()
        threading.Thread(target=lambda: (logger.warning("recording started"), done.set()), daemon=True).start()
        assert done.wait(1.0)
        let_go.set()
        handler.flush()
        assert "recording started" in lines
    finally:
        let_go.set()
        logger.removeHandler(handler)
        handler.close()


def test_stream_report_counts_late_ticks_from_the_stream_and_the_computers_own_cpu(tmp_path, monkeypatch):
    """Maple, Mac build 9: late ticks counted since the app started, and "CPU 6% of the PC, PC CPU 0%" (the whole
    computer's use measured from whoever asked psutil last)."""
    from collections import namedtuple

    import psutil

    from sprigcast.core.events import Stats

    Times = namedtuple("Times", "user system idle")
    times = iter([Times(10.0, 5.0, 85.0), Times(13.0, 7.0, 90.0)])  # 5 busy of 10: 50%
    monkeypatch.setattr(psutil, "cpu_times", lambda: next(times))
    monkeypatch.setattr(psutil, "cpu_percent", lambda *a, **k: 0.0)
    now = [100.0]
    st = _St("Twitch (horizontal)", "live_zzkey")
    report = logbook.StreamReport(_Session([("horizontal", st)]), folder=tmp_path, clock=lambda: now[0],
                                  now=datetime(2026, 12, 12, 10, 0, 0))
    for second, late in ((1, 5000), (7, 5004)):  # 5000 late before the stream started
        now[0] = 100.0 + second
        report.tick(Stats(60.0, 3.2, late))
    report.finish([])
    report.wait_written()
    text = report.path.read_text(encoding="utf-8")
    assert "0 late ticks" in text and "4 late ticks" in text and "5000 late ticks" not in text
    assert "computer CPU 50%" in text and "PC CPU" not in text


def test_a_closing_com_note_is_taken_out_of_crash_log():
    """Dew, 0.7 build 11: pressing Close wrote COM's handled 0x8001010d just before the notes were turned off."""
    from sprigcast.app import logbook

    run = ("\n=== SprigCast run 0.7 pid 1 started 2026-12-29 12:00:00\n"
           "Windows fatal exception: code 0x8001010d\n\nStack (most recent call first):\n"
           '  File "main.py", line 835 in run\n  File "main.py", line 860 in <module>\n'
           "closing: crash notes off from here (the crash guard still writes a dump)\n")
    real = ("\n=== SprigCast run 0.7 pid 2 started 2026-12-29 13:00:00\n"
            "Windows fatal exception: code 0x8001010d\n\nStack (most recent call first):\n"
            '  File "main.py", line 835 in run\n'
            "\n=== SprigCast run 0.7 pid 3 started 2026-12-29 14:00:00\n"
            "Windows fatal exception: access violation\n"
            "closing: crash notes off from here (the crash guard still writes a dump)\n")
    tidy, gone = logbook.drop_closing_notes(run + real)
    assert gone == 1 and "pid 1 started" in tidy and tidy.count("0x8001010d") == 1  # pid 2's stays (no close after)
    assert "access violation" in tidy and tidy.count("closing: crash notes off") == 2


def test_finishing_a_stream_report_doesnt_wait_for_its_writer(tmp_path):
    """Mike, build 11: End Stream held the window 1.4 s while finish() joined the report's writer thread."""
    import threading
    import time as _time

    from sprigcast.app.logbook import StreamReport

    class Session:
        streamers: list = []

    report = StreamReport(Session(), folder=tmp_path)
    gate = threading.Event()
    report._lines.put(("held", [lambda text: gate.wait(10) and text]))  # the writer is stuck on a slow line
    started = _time.monotonic()
    report.finish(["last line"])
    assert _time.monotonic() - started < 0.5 and report._writer.is_alive()
    gate.set()
    report.wait_written()
    text = report.path.read_text(encoding="utf-8")
    assert not report._writer.is_alive() and "held" in text and "last line" in text
