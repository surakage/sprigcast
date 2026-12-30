"""What SprigCast tells streamers is as accurate as it can be (user 2026-12-03: "make sure optimize, garden check
and anything that collect data to share with the streamer is accurate so it does not give them misleading
information or suggestions")."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest


def test_garden_level_is_how_things_go_now_not_one_old_dropped_frame():
    from sprigcast.app.garden_check import GardenSnapshot

    # 3 frames dropped an hour ago out of 200,000, everything fine since: all good, not "A few bumps" for good.
    assert GardenSnapshot(dropped=3, due=200_000, word="Smooth").level() == "good"
    assert GardenSnapshot(dropped=3, due=200_000, word="Busy").level() == "warning"
    assert GardenSnapshot(word="Struggling").level() == "bad"
    # A PC without a graphics-card encoder: the check is quiet, not a warning.
    assert GardenSnapshot(checks=[("GPU encoder", None, "")]).level() == "good"


def test_dropped_share_text():
    from sprigcast.app.garden_check import share_text

    assert share_text(0) == "0%" and share_text(3 / 200_000) == "<0.1%" and share_text(0.023) == "2.3%"


def test_recording_row_by_the_share_of_frames_the_file_is_short_of():
    from sprigcast.app.garden_check import recording_row

    def rec(dropped, eased, share):
        return SimpleNamespace(dropped=dropped, eased=eased, short_share=lambda: share)

    assert recording_row(rec(3, 0, 3 / 108_000))[:2] == ("good", "Good")  # 3 frames in an hour
    level, word, detail = recording_row(rec(100, 264, 0.13))  # 264 left out counted, not only the 100 dropped
    assert (level, word) == ("bad", "Trouble") and detail.startswith("364 dropped")
    assert recording_row(rec(20, 0, 0.02))[:2] == ("warning", "Busy")


def test_disk_is_low_by_how_long_a_recording_fits():
    from sprigcast.app.garden_check import disk_low, recording_hours

    assert recording_hours(10, 70_000) * 60 == pytest.approx(20.45, abs=0.1)  # 10 GB (as Explorer counts) at 70 Mbps
    assert disk_low(10, recording_hours(10, 70_000))
    assert not disk_low(9, recording_hours(9, 2_500))  # 9 GB at 2.5 Mbps: 8 hours
    assert disk_low(5, None) and not disk_low(50, None)  # bitrate unknown: the old 10 GB line


def test_doctor_disk_and_all_good_say_only_what_was_checked():
    from sprigcast.app import doctor
    from sprigcast.core.scene import Canvas, SceneCollection

    def SceneCollection_():
        return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])

    c = doctor.Checkup(collection=SceneCollection_(), has_key=lambda ref: True, free_gb=10.0, recording_planned=True,
                       recording_kbps=70_000)
    texts = [f.text for f in doctor.examine(c)]
    assert any("about 20 minutes of recording" in t for t in texts)
    c = doctor.Checkup(collection=SceneCollection_(), has_key=lambda ref: True, free_gb=9.0, recording_planned=True,
                       recording_kbps=2_500)
    assert not any(f.area == "Disk" for f in doctor.examine(c))


def test_optimize_gauge_adds_x264_to_what_the_cpu_already_does():
    from sprigcast.app import optimize
    from sprigcast.core.scene import Canvas, SceneCollection

    p = optimize.PcProfile(threads=8, memory_gb=16, codec="libx264", x264_ms_720=4.0, wants_stream=False)
    c = SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)])
    quiet, _ = optimize.room(p, c, (720, 30))
    p.extra[optimize.BUSY] = 50.0
    busy, _ = optimize.room(p, c, (720, 30))
    # The encode adds to the 50% already in use (the larger of the two read "50%"): past 50 / CPU_FULL.
    assert busy > quiet and busy > round(50 / optimize.CPU_FULL)


@pytest.mark.skipif(not os.environ.get("CI") and sys.platform == "win32", reason="spawns a child process")
def test_resource_meter_counts_sprigcasts_helpers():
    psutil = pytest.importorskip("psutil")
    from sprigcast.app import resources

    child = subprocess.Popen([sys.executable, "-c", "import time\nx = bytearray(60_000_000)\ntime.sleep(30)"])
    try:
        meter = resources.ResourceMeter(gpu=False)
        deadline = time.monotonic() + 10
        sample = meter.sample()
        while not meter._helpers and time.monotonic() < deadline:
            time.sleep(0.1)
        time.sleep(0.5)  # the child's 60 MB written
        sample = meter.sample()
        assert sample["helpers"] >= 1
        assert sample["ram_mb"] >= sample["own_ram_mb"] + 40  # the helper's memory counted in
        assert sample["own_ram_mb"] < sample["ram_mb"]
        # The high-memory warning stays on the main process, as its limit was set for.
        assert resources.ram_warning({"ram_mb": 5000, "own_ram_mb": 500}) == ""
    finally:
        child.kill()
        child.wait()
        meter.stop()
        del psutil


def test_shared_stream_names_the_encoder_when_the_upload_wasnt_the_wait():
    from sprigcast.output import shared_stream

    st = shared_stream.StreamLink.__new__(shared_stream.StreamLink)
    st.connected, st._connected_at, st.delay_s = True, -1000.0, 0
    st.backlog_seconds = lambda: 0.0
    level, why = st._judge_health(10.0, (9.0, 0, 0, 0.0), (10.0, 50, 10, 0.0))
    assert level == "bad" and "encoder" in why
    level, why = st._judge_health(10.0, (9.0, 0, 0, 0.0), (10.0, 50, 10, 0.9))
    assert "upload" in why


def test_frames_let_go_for_a_backlog_are_the_connection_not_the_encoder():
    """User's PC, 0.7 build 13: Twitch took nothing for 5 s, 4 s of picture waited, encoding took 5 ms of 16.7, and
    the Live card said "falling behind: encoder overloaded" (the send under way isn't counted until it returns)."""
    from sprigcast.output import shared_stream, stream

    for cls in (shared_stream.StreamLink, stream.Streamer):
        st = cls.__new__(cls)
        st.connected, st._connected_at, st.delay_s = True, -1000.0, 0
        st._video = SimpleNamespace(qsize=lambda: 0, maxsize=10)
        st.backlog_seconds = lambda: 4.0
        level, why = st._judge_health(10.0, (9.0, 0, 0, 0.0), (10.0, 50, 10, 0.0))
        assert level == "bad" and "upload" in why and "encoder" not in why, cls
        st.backlog_seconds = lambda: 0.0
        level, why = st._judge_health(10.0, (9.0, 0, 0, 0.0), (10.0, 50, 10, 0.0))
        assert "encoder" in why, cls  # nothing waiting and no wait on the network: still the encoder


def test_the_end_of_stream_line_names_a_connection_that_held_the_stream_up():
    """User's PC, 0.7 build 13: 5,282 of 202,640 frames dropped in the first 2 minutes (4 s of picture waiting, 2
    reconnects); averaged over 56 minutes the network wait was 10%, and the line said "probably brief hiccups"."""
    from sprigcast.output.stream import held_up

    st = SimpleNamespace(peak_backlog=4.01, longest_stall=1.6, reconnects=2)
    assert held_up(st) == "4.0 s of picture waiting, 2 reconnects"
    assert held_up(SimpleNamespace(peak_backlog=0.3, longest_stall=1.6, reconnects=0)) == "a send waited 1.6 s"
    assert held_up(SimpleNamespace(peak_backlog=0.3, longest_stall=0.2, reconnects=0)) == ""


def test_a_quiet_or_muted_mic_is_not_a_bump_on_a_recording_going_fine():
    """User 2026-12-03: a clean one-minute recording read "A few bumps" because the mic had been quiet half a
    minute. Muted on purpose is said as it is; quiet counts only after MIC_QUIET_S on air."""
    from sprigcast.app import main_window
    from sprigcast.app.garden_check import GardenSnapshot

    def checks(muted, quiet_for):
        mic = SimpleNamespace(id="mic", kind="audio_input", settings={"muted": muted})
        me = SimpleNamespace(collection=SimpleNamespace(sources=[mic]), streaming=None, recording=object(),
                             _heard_at={"mic": time.monotonic() - quiet_for}, _encode_sessions=lambda: [])
        snap = SimpleNamespace(disk_gb=None)
        got = main_window.MainWindow._garden_checks(me, snap)
        return [c for c in got if c[0].startswith("Mic ")][0]

    assert checks(False, 40)[1] is True  # half a minute without talking: still heard
    assert checks(False, 40)[0] == "Mic heard"
    assert checks(True, 600)[1] is None and "muted" in checks(True, 600)[2]
    assert checks(True, 600)[0] == "Mic muted"  # (Dew, 0.7 build 5) never "Mic Heard" for a mic not heard
    assert checks(False, main_window.MIC_QUIET_S + 5)[1] is False
    assert GardenSnapshot(checks=[checks(True, 600)]).level() == "good"


def test_helpers_are_found_from_the_shared_snapshot_on_windows(monkeypatch):
    """Dew, build 39: psutil's children() every 10 s held Python's lock long enough to make frames ~30 ms late."""
    from sprigcast.app import resources
    from sprigcast.sources import app_audio

    monkeypatch.setattr(resources.sys, "platform", "win32")
    monkeypatch.setattr(app_audio, "running_processes",
                        lambda: [(10, 1, "sprigcast.exe"), (11, 10, "helper.exe"), (12, 11, "ffmpeg.exe"),
                                 (13, 1, "game.exe")])

    class Me:
        pid = 10

        def children(self, recursive=True):
            raise AssertionError("psutil's walk is not used on Windows")

    assert resources._child_pids(Me()) == {11, 12}
