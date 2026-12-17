"""Mikedog151's build 38 reports (AMD E2-7110, 4 GB, hard drive, 2026-12-03): a crash while live with only "in
unknown" to go on, freezes of 16-69 s while live once Windows paged SprigCast out, and a capture card's sound
delivered at half speed for 16 minutes."""

from __future__ import annotations

import struct
import zipfile
from datetime import datetime
from pathlib import Path


def test_a_slow_device_is_said_and_opened_again():
    from sprigcast.audio.native_mixer import SLOW_FOR_S, SLOW_REOPENS, SlowDevice

    watch, frames, said = SlowDevice(), 0, []
    for second in range(12):  # full speed: nothing
        said.append(watch.feed(float(second), frames, 48_000))
        frames += 48_000
    assert set(said) == {None}
    said = []
    for second in range(12, 12 + int(SLOW_FOR_S) + 2):  # 25,000 of 48,000 a second
        said.append(watch.feed(float(second), frames, 48_000))
        frames += 25_000
    assert "started" in said or "reopen" in said
    assert said.count("reopen") == 1 and watch.reopens == 1  # once, then at most every SLOW_REOPEN_EVERY_S


def test_a_device_that_stays_slow_is_left_alone_after_a_few_tries(monkeypatch):
    from sprigcast.audio import native_mixer
    from sprigcast.audio.native_mixer import SLOW_REOPENS, SlowDevice

    monkeypatch.setattr(native_mixer, "SLOW_REOPEN_EVERY_S", 0.0)
    watch, frames, t, said = SlowDevice(), 0, 0.0, []
    for _ in range(200):
        said.append(watch.feed(t, frames, 48_000))
        t += 1.0
        frames += 20_000
    # The same short rate after a reopen: no better, left after one (Lichen, build 18)
    assert said.count("reopen") == 1 and said.count("no better") == 1
    monkeypatch.setenv("SPRIGCAST_SLOW_DEVICE_TRY_ALL", "1")  # each try in turn, then given up
    watch, frames, t, said = SlowDevice(), 0, 0.0, []
    for _ in range(200):
        said.append(watch.feed(t, frames, 48_000))
        t += 1.0
        frames += 20_000
    assert said.count("reopen") == SLOW_REOPENS and said.count("gave up") == 1


def test_a_device_that_delivers_nothing_is_quiet_not_slow():
    from sprigcast.audio.native_mixer import SlowDevice

    watch = SlowDevice()
    assert all(watch.feed(float(s), 0, 48_000) is None for s in range(30))  # a capture card with no signal



def test_a_device_that_stopped_and_came_back_isnt_slow():
    """The sound server restarting (L1-Ubuntu 0.6-5): 2 s with nothing, then full rate. Counted over the window,
    that read as 38,000 of 48,000 and reopened the device in the same second as the engine's own reconnect."""
    from sprigcast.audio.native_mixer import SlowDevice

    watch, frames, said, t = SlowDevice(), 0, [], 0.0
    while t < 20.0:  # polled 5 times a second, as the mixer does
        said.append(watch.feed(t, frames, 48_000))
        if not 8.0 <= t < 10.0:  # stopped for 2 s
            frames += 48_000 // 5
        t += 0.2
    assert set(said) <= {None, "paused"} and said.count("paused") == 1, said


def test_a_slow_device_coming_back_is_said():
    from sprigcast.audio import native_mixer
    from sprigcast.audio.native_mixer import SlowDevice

    watch, frames, said = SlowDevice(), 0, []
    watch.reopened_at = 1e9  # no reopening in this test
    for s in range(15):
        said.append(watch.feed(float(s), frames, 48_000))
        frames += 25_000
    for s in range(15, 40):
        said.append(watch.feed(float(s), frames, 48_000))
        frames += 48_000
    assert "started" in said and said[-1] is None and "recovered" in said
    del native_mixer


def _minidump(tmp: Path) -> Path:
    """A small minidump: one module (named by a full path with a user's folder), an access violation in it, and the
    crashing thread's stack holding a return address into it."""
    base, size = 0x7FF000000000, 0x100000
    name = "C:\\Users\\mike\\AppData\\Local\\SprigCast\\sprigcore.dll".encode("utf-16-le")
    header_size, dir_at = 32, 32
    streams = []
    blobs = bytearray()
    start = dir_at + 3 * 12

    def put(data: bytes) -> int:
        at = start + len(blobs)
        blobs.extend(data)
        return at

    name_rva = put(struct.pack("<I", len(name)) + name)
    stack = struct.pack("<QQQ", 0x1234, base + 0x5678, 0x9)
    stack_rva = put(stack)
    context = bytearray(0x4D0)
    struct.pack_into("<Q", context, 0x98, 0x1000)  # rsp: the start of the stack
    struct.pack_into("<Q", context, 0xF8, base + 0x42)  # rip
    context_rva = put(bytes(context))
    module = struct.pack("<QIIII", base, size, 0, 0, name_rva) + bytes(52) + bytes(32)
    modules_rva = put(struct.pack("<I", 1) + module)
    streams.append((4, 4 + len(module), modules_rva))
    exception = struct.pack("<IIIIQQII", 7, 0, 0xC0000005, 0, 0, base + 0x42, 2, 0) + \
        struct.pack("<QQ", 0, 0x10) + bytes(13 * 8) + struct.pack("<II", len(context), context_rva)
    exception_rva = put(exception)
    streams.append((6, len(exception), exception_rva))
    thread = struct.pack("<IIIIQQII", 7, 0, 0, 0, 0, 0x1000, len(stack), stack_rva) + struct.pack("<II", 0, 0)
    threads_rva = put(struct.pack("<I", 1) + thread)
    streams.append((3, 4 + len(thread), threads_rva))
    head = b"MDMP" + struct.pack("<IIIIIQ", 0xA793, len(streams), dir_at, 0, 0, 0)
    assert len(head) == header_size
    directory = b"".join(struct.pack("<III", *entry) for entry in streams)
    path = tmp / "crash 2026-12-03 14-46-19 pid11132.dmp"
    path.write_bytes(head + directory + bytes(blobs))
    return path


def test_a_crash_dump_is_read_into_lines_without_folders(tmp_path):
    from sprigcast.app.dump_summary import summary

    lines = summary(_minidump(tmp_path))
    text = "\n".join(lines)
    assert "access violation (0xC0000005) at sprigcore.dll+0x42, thread 7" in text
    assert "while reading address 0x10" in text
    assert "sprigcore.dll+0x5678" in text  # the return address on the stack
    assert "mike" not in text and "Users" not in text  # module names only, never their folders
    assert summary(tmp_path / "missing.dmp") == []
    (tmp_path / "junk.dmp").write_bytes(b"MDMP" + bytes(10))
    assert summary(tmp_path / "junk.dmp") in ([], ["junk.dmp: couldn't be read whole"])


def test_the_report_carries_where_the_newest_dump_crashed(tmp_path):
    from sprigcast.app import tester_report

    logs = tmp_path / "logs"
    logs.mkdir()
    _minidump(logs)
    (logs / "crash.log").write_text("Windows fatal exception: access violation\n")
    target = tester_report.build(tmp_path / "report.zip", log_folder=logs, about=[], now=datetime.now())
    with zipfile.ZipFile(target) as z:
        names = z.namelist()
        assert "logs/crash dump.txt" in names
        assert not any(n.endswith(".dmp") for n in names)  # the dump itself stays on the PC
        assert "sprigcore.dll+0x42" in z.read("logs/crash dump.txt").decode()


def test_memory_is_held_while_live_on_a_low_memory_pc(monkeypatch):
    from sprigcast.core import pacing

    calls = []

    class Kernel:
        @staticmethod
        def GetCurrentProcess():
            return 1

        @staticmethod
        def SetProcessWorkingSetSizeEx(_proc, low, high, flags):
            calls.append((low, high, flags))
            return 1

    monkeypatch.setattr(pacing, "_held", False)
    monkeypatch.setattr(pacing, "_hold_refused", False)
    assert pacing.hold_working_set(True, kernel32=Kernel)
    assert calls[-1][0] == pacing.HOLD_MB * 1024 * 1024 and calls[-1][2] & pacing.HARDWS_MIN_ENABLE
    assert pacing.hold_working_set(True, kernel32=Kernel) and len(calls) == 1  # asked once, not every tick
    assert pacing.hold_working_set(False, kernel32=Kernel)
    assert calls[-1][2] & pacing.HARDWS_MIN_DISABLE and not pacing._held


def test_memory_hold_is_asked_once_when_windows_refuses(monkeypatch):
    from sprigcast.core import pacing

    calls = []

    class Kernel:
        @staticmethod
        def GetCurrentProcess():
            return 1

        @staticmethod
        def SetProcessWorkingSetSizeEx(*args):
            calls.append(args)
            return 0

    monkeypatch.setattr(pacing, "_held", False)
    monkeypatch.setattr(pacing, "_hold_refused", False)
    assert not pacing.hold_working_set(True, kernel32=Kernel)
    assert not pacing.hold_working_set(True, kernel32=Kernel) and len(calls) == 1


def test_icons_are_drawn_for_the_screens_attached_only():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import icons

    QApplication.instance() or QApplication([])
    ratios = icons._screen_ratios()
    assert 1.0 in ratios and len(ratios) <= 2  # not all seven scales
    made = icons.icon("monitor", "#ffffff", 18)
    assert made.availableSizes()


def test_what_plays_on_windows_is_not_judged_by_its_rate(monkeypatch):
    """A voice chat app gives sound only while someone talks: not choppy, never opened again (E2-7110, build 13)."""
    from sprigcast.audio import native_mixer

    monkeypatch.setattr(native_mixer.sys, "platform", "win32")
    assert native_mixer.judged_by_speed(("Microphone (fifine)", False))  # a recording device: judged
    assert not native_mixer.judged_by_speed(("", True))  # desktop sound
    assert not native_mixer.judged_by_speed(("", 3))  # App sound / everything else (sprigcore.APPS, OTHERS)
    assert native_mixer.judged_by_speed(None)
    monkeypatch.setattr(native_mixer.sys, "platform", "linux")
    assert native_mixer.judged_by_speed(("monitor", True))  # a sound server's monitor plays silence: judged
