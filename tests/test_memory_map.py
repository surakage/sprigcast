import sys
import types

import pytest

from sprigcast.core import memory_map as mm


def test_the_summary_groups_private_memory_by_block_and_names_the_biggest():
    MB = mm.MB
    regions = [
        (0x1000, 40 * MB, mm.MEM_COMMIT, mm.MEM_PRIVATE),  # one 64 MB block in two regions
        (0x1000, 24 * MB, mm.MEM_COMMIT, mm.MEM_PRIVATE),
        (0x9000, 2 * MB, mm.MEM_COMMIT, mm.MEM_PRIVATE),
        (0xA000, 8 * MB, 0x2000, mm.MEM_PRIVATE),  # reserved, not committed: not counted
        (0xB000, 10 * MB, mm.MEM_COMMIT, mm.MEM_MAPPED),
        (0xC000, 30 * MB, mm.MEM_COMMIT, mm.MEM_IMAGE),
    ]
    line = mm.summarize(regions)
    assert line == ("private 66 MB in 2 blocks (biggest 64, 2 MB; 64 MB in 1 of 16 MB or more), shared 10 MB, "
                    "program files 30 MB")


def test_on_linux_there_is_no_map_and_nothing_is_started(monkeypatch):
    import threading

    started = []
    monkeypatch.setattr(threading.Thread, "start", lambda self: started.append(self))
    monkeypatch.setattr(mm.sys, "platform", "linux")
    assert mm.memory_map_line() is None and mm.graphics_memory() is None
    mm.log_memory_map()
    assert started == []


def test_the_memory_line_also_logs_the_map(monkeypatch):
    from sprigcast.core import pacing

    asked = []
    monkeypatch.setattr(mm, "log_memory_map", lambda *a, **k: asked.append(1))
    monkeypatch.setattr(pacing, "_memory_logged", None)
    assert pacing.watch_memory(now=1000.0).startswith("memory now:")
    assert asked == [1]


def test_big_blocks_say_how_they_were_allocated_and_which_are_heaps():
    MB = mm.MB
    regions = [
        (0x1000, 32 * MB, mm.MEM_COMMIT, mm.MEM_PRIVATE, 0x04),
        (0x5000, 21 * MB, mm.MEM_COMMIT, mm.MEM_PRIVATE, 0x404),  # a driver's write-combined upload memory
        (0x9000, 40 * MB, mm.MEM_COMMIT, mm.MEM_PRIVATE, 0x40),
        (0xA000, 2 * MB, mm.MEM_COMMIT, mm.MEM_PRIVATE, 0x04),  # small: left out
    ]
    assert mm.big_blocks(regions, heaps=frozenset({0x1000})) == \
        "40 MB execute-read-write, 32 MB read-write heap, 21 MB read-write write-combined"
    assert mm.big_blocks([(0x1000, 20 * MB, mm.MEM_COMMIT, mm.MEM_PRIVATE)]) == "20 MB"  # no protection known


def test_program_files_are_added_up_per_module():
    MB = mm.MB
    regions = [(0x1, 100 * MB, mm.MEM_COMMIT, mm.MEM_IMAGE, 0x80), (0x1, 80 * MB, mm.MEM_COMMIT, mm.MEM_IMAGE, 0x80),
               (0x2, 30 * MB, mm.MEM_COMMIT, mm.MEM_IMAGE, 0x80), (0x3, 5 * MB, 0x2000, mm.MEM_IMAGE, 0x80)]
    names = {0x1: "Qt6WebEngineCore.dll", 0x2: "avcodec-61.dll"}
    assert mm.program_files(regions, names.get) == "Qt6WebEngineCore.dll 180 MB, avcodec-61.dll 30 MB"


def test_an_encoder_starting_logs_the_map_before_and_after_once_for_encoders_starting_together(monkeypatch):
    asked = []
    monkeypatch.setattr(mm, "log_memory_map", lambda reason="", after_s=0.0: asked.append((reason, after_s)))
    monkeypatch.setattr(mm, "_encoder_logged", 0.0)
    mm.around_encoder("stream-horizontal")
    mm.around_encoder("horizontal")  # the recording, a moment later: the same pair covers it
    assert asked == [("before stream-horizontal starts", 0.0),
                     ("10 s after stream-horizontal started", mm.ENCODER_AFTER_S)]



def test_a_second_camera_in_the_same_pair_is_named(monkeypatch, caplog):
    import logging

    from sprigcast.core import memory_map as mm

    monkeypatch.setattr(mm, "log_memory_map", lambda reason="", after_s=0.0: None)
    monkeypatch.setattr(mm, "_encoder_logged", 0.0)
    with caplog.at_level(logging.INFO, logger=mm.log.name):
        mm.around_encoder("camera camera-2")
        mm.around_encoder("camera camera-3")
    assert "memory map: camera camera-3 starts too, in the camera camera-2 pair" in caplog.text


def test_the_threads_line_names_no_native_threads_when_they_cant_be_read(monkeypatch):
    from sprigcast.core import pacing
    from sprigcast.tools.cpuwhere import CpuWatch

    monkeypatch.setattr(CpuWatch, "_times", staticmethod(dict))
    assert pacing.native_threads() == ""


def test_the_memory_map_line_says_what_the_engine_holds(monkeypatch):
    """Gameplay's 34 browser pages added ~1 GB on its first wake (PC 2026-11-24): the engine says whose."""
    from sprigcast.core import memory_map

    monkeypatch.setattr(memory_map, "engine_holds", lambda: "3 sources 25 MB on the card")
    assert memory_map.engine_note() == "3 sources 25 MB on the card"

    def broken():
        raise RuntimeError("the engine's frame is stuck")

    monkeypatch.setattr(memory_map, "engine_holds", broken)
    assert memory_map.engine_note() == ""
    monkeypatch.setattr(memory_map, "engine_holds", None)
    assert memory_map.engine_note() == ""


def test_heap_summary_and_compact_only_touch_the_process_heap(monkeypatch):
    """Mikedog151, 0.6 build 9: HeapSummary on a DLL's heap destroyed between GetProcessHeaps and the call crashed
    the app from the memory map thread. Only the process's own heap is asked about or compacted."""
    import ctypes
    import types

    from sprigcast.core import memory_map

    asked = []

    class Fn:
        def __init__(self, name):
            self.name = name

        def __call__(self, *args):
            first = args[0] if args else None
            asked.append((self.name, first.value if isinstance(first, ctypes.c_void_p) else first))
            if self.name == "GetProcessHeap":
                return 0x1000
            if self.name == "GetProcessHeaps":
                raise AssertionError("other heaps must not be touched")
            return 0  # HeapSummary fails, HeapCompact gives back nothing

    kernel32 = types.SimpleNamespace(**{n: Fn(n) for n in ("GetProcessHeap", "GetProcessHeaps", "HeapSummary",
                                                            "HeapCompact")})
    monkeypatch.setattr(ctypes, "WinDLL", lambda name: kernel32, raising=False)
    memory_map.windows_heap_use()
    memory_map.compact_heaps()
    touched = {heap for name, heap in asked if name in ("HeapSummary", "HeapCompact")}
    assert touched == {0x1000}


def test_no_encoder_maps_on_a_weak_pc(monkeypatch):
    """An AMD E2-7110's window stood still 1,671 ms at go live while the map was walked (report 2026-12-13)."""
    from sprigcast.core import memory_map

    asked = []
    monkeypatch.setattr(memory_map, "log_memory_map", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(memory_map, "_encoder_logged", 0.0)
    monkeypatch.setattr(memory_map, "_weak_pc", lambda: True)
    memory_map.around_encoder("stream")
    assert asked == []
    monkeypatch.setattr(memory_map, "_weak_pc", lambda: False)
    memory_map.around_encoder("stream")
    assert len(asked) == 2


def test_while_live_the_memory_line_leaves_the_walks_out_unless_memory_grew(monkeypatch):
    """Owner's PC, build 19: every late-tick bump while live came with a "memory now" + "memory map" pair."""
    from sprigcast.core import pacing

    asked = []
    monkeypatch.setattr(mm, "log_memory_map", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(pacing, "log_helper_memory", lambda *a: asked.append(("helpers",) + a))
    monkeypatch.setattr(pacing, "SHOW_ON", True)
    monkeypatch.setattr(pacing, "_memory_logged", None)
    monkeypatch.setattr(pacing, "_map_was", 0.0)
    monkeypatch.setattr(pacing, "_map_at", None)
    assert pacing.watch_memory(now=1000.0).startswith("memory now:")
    assert asked == []
    monkeypatch.setattr(pacing, "_memory_was", 1.0)
    monkeypatch.setattr(pacing, "_committed_mb", lambda: 1000.0)
    assert "grew" in pacing.watch_memory(now=1010.0)
    assert len(asked) == 2


def test_while_live_a_slow_climb_gets_a_map_too(monkeypatch):
    """The 24/7 show, build 5: 635 to 1,050 MB in 19 hours, never 200 MB in ten minutes, so no map said what grew."""
    from sprigcast.core import pacing

    asked, have = [], [600.0]
    monkeypatch.setattr(mm, "log_memory_map", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(mm, "_weak_pc", lambda: False)
    monkeypatch.setattr(pacing, "log_helper_memory", lambda *a: asked.append(("helpers",) + a))
    monkeypatch.setattr(pacing, "SHOW_ON", True)
    monkeypatch.setattr(pacing, "_memory_logged", None)
    monkeypatch.setattr(pacing, "_memory_switch_due", None)
    monkeypatch.setattr(pacing, "_map_was", 0.0)
    monkeypatch.setattr(pacing, "_map_at", None)
    monkeypatch.setattr(pacing, "_committed_mb", lambda: have[0])
    for i in range(25):  # 10 MB every ten minutes
        assert pacing.watch_memory(now=1000.0 + 600.0 * i).startswith("memory now:")
        have[0] += 10.0
    assert asked == [("climbed 100 MB since the last map",)] * 2
    monkeypatch.setattr(mm, "_weak_pc", lambda: True)  # a weak PC: never while live
    have[0] += 500.0
    assert pacing.watch_memory(now=1000.0 + 600.0 * 25).startswith("memory now")
    assert len(asked) == 2


def test_a_long_show_gets_a_map_every_six_hours(monkeypatch):
    """The Mac's 24/7, build 8: 5 MB an hour all night, so the last map was from its second hour."""
    from sprigcast.core import pacing

    asked, have = [], [990.0]
    monkeypatch.setattr(mm, "log_memory_map", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(mm, "_weak_pc", lambda: False)
    monkeypatch.setattr(pacing, "SHOW_ON", True)
    monkeypatch.setattr(pacing, "_memory_logged", None)
    monkeypatch.setattr(pacing, "_memory_switch_due", None)
    monkeypatch.setattr(pacing, "_map_was", 0.0)
    monkeypatch.setattr(pacing, "_map_at", None)
    monkeypatch.setattr(pacing, "_committed_mb", lambda: have[0])
    for i in range(6 * 13):  # 13 hours, a line every ten minutes
        assert pacing.watch_memory(now=1000.0 + 600.0 * i).startswith("memory now:")
        have[0] += 1.0
    assert asked == [("+36 MB in the 6 hours since the last map",)] * 2


def test_a_macs_memory_is_added_up_by_what_it_is_for():
    from sprigcast.core import mac_memory as mac

    MB = mm.MB
    found = [(2, 30 * MB), (7, 12 * MB), (100, 90 * MB), (240, 4 * MB), (33, 100), (1, 200 * MB)]
    assert mac.by_purpose(found) == "malloc 242 MB, graphics driver 90 MB, kind 240 4 MB"
    # the sizes macOS counts in ints (mach/task_info.h, mach/vm_region.h)
    assert mac.ctypes.sizeof(mac.VmInfo) == 152 and mac.ctypes.sizeof(mac.Region) == 76


def test_a_macs_line_has_the_engines_own_count(monkeypatch):
    from sprigcast.core import mac_memory as mac

    monkeypatch.setattr(mm.sys, "platform", "darwin")
    monkeypatch.setattr(mac, "map_parts", lambda: ["footprint 640 MB"])
    monkeypatch.setattr(mm, "engine_holds", lambda: "12 sources 3 MB")
    assert mm.memory_map_line("after a bloom switch") == \
        "memory map (after a bloom switch): footprint 640 MB; engine 12 sources 3 MB"
    monkeypatch.setattr(mac, "map_parts", lambda: 1 / 0)
    assert "unreadable" in mm.memory_map_line()  # never in the way


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS only")
def test_a_mac_reads_its_own_memory():
    import re

    from sprigcast.core import mac_memory as mac

    kept = b"x" * (64 * mm.MB)  # noqa: F841 (held while the line is made)
    line = "; ".join(mac.map_parts())
    whole = int(re.search(r"footprint (\d+) MB", line)[1])
    assert 64 <= whole < 4000 and int(re.search(r"written to: .*?malloc (\d+) MB", line)[1]) >= 64, line
    assert int(re.search(r"malloc (\d+) MB in use", line)[1]) >= 64, line


def test_maps_that_arent_an_encoders_wait_their_gap(monkeypatch):
    """Dew, build 13: 78 maps in 3.5 hours, four of them holding everything over half a second."""
    from sprigcast.core import memory_map as mm

    started = []
    monkeypatch.setattr(mm.sys, "platform", "win32")
    monkeypatch.setattr(mm.threading, "Thread", lambda *a, **k: types.SimpleNamespace(start=lambda: started.append(1)))
    now = [1000.0]
    monkeypatch.setattr(mm.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(mm, "_map_done", [-1e9])
    mm.log_memory_map("garden switch", gap_s=mm.MAP_GAP_S)
    now[0] += 60
    mm.log_memory_map("rest", gap_s=mm.MAP_GAP_S)  # a minute later: skipped
    mm.log_memory_map("before stream starts")  # an encoder's pair: always
    now[0] += mm.MAP_GAP_S + 1
    mm.log_memory_map("rest", gap_s=mm.MAP_GAP_S)
    assert len(started) == 3


def test_a_camera_opening_soon_after_a_map_takes_no_new_pair(monkeypatch):
    """Dew, build 14: each garden's camera mapped at its first switch, the walk busy in three 1.4-2.6 s waits."""
    asked = []
    monkeypatch.setattr(mm, "_weak_pc", lambda: False)
    monkeypatch.setattr(mm, "log_memory_map", lambda *a, **k: asked.append(a[0]))
    monkeypatch.setattr(mm, "_encoder_logged", -1e9)
    now = [5000.0]
    monkeypatch.setattr(mm.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(mm, "_map_done", [now[0] - 60])
    mm.around_encoder("camera capture-4", gap_s=mm.MAP_GAP_S)
    assert asked == []
    mm.around_encoder("stream")  # going live still gets its pair
    assert len(asked) == 2


def test_no_encoder_map_just_after_a_switch_and_clips_wait_their_gap(monkeypatch, caplog):
    """Dew, build 16: Clips restarting on a switch to Main walked the address space (840 ms on the window); the
    clips' encoder's map came three times in 2.5 min."""
    from sprigcast.core import memory_map
    from sprigcast.output import recorder

    asked = []
    monkeypatch.setattr(memory_map, "log_memory_map", lambda *a, **k: asked.append(a))
    monkeypatch.setattr(memory_map, "_encoder_logged", 0.0)
    monkeypatch.setattr(memory_map, "_weak_pc", lambda: False)
    monkeypatch.setattr(memory_map.opening, "too_soon_for_a_map", lambda: False)
    monkeypatch.setattr(memory_map, "_switched_at", [-1e9])
    memory_map.switched()
    import logging

    with caplog.at_level(logging.INFO, logger=memory_map.log.name):
        memory_map.around_encoder("replay-horizontal")
    assert asked == []
    assert "memory map: replay-horizontal starts 0.0 s after a garden or path switch; no map now" in caplog.text
    monkeypatch.setattr(memory_map, "_switched_at", [-1e9])
    given = []
    monkeypatch.setattr(memory_map, "around_encoder", lambda name, gap_s=0.0: given.append((name, gap_s)))
    for stem in ("replay-horizontal", "horizontal"):
        fake = types.SimpleNamespace(_thread=types.SimpleNamespace(name=f"sprigcast-{stem}", start=lambda: None))
        recorder.Recorder.start(fake)
    assert given == [("replay-horizontal", memory_map.MAP_GAP_S), ("horizontal", 0.0)]
