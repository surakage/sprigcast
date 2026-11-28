"""A recording says how many frames the PC didn't draw in time (a CPU-drawn PC recorded 16 fps of a 30 fps file
and the log said "0 frames dropped"; sim PC, 2026-11-28)."""
from types import SimpleNamespace

from sprigcast.output.recorder import RecordingSession


def test_missed_frames_are_the_engines_late_ticks_since_the_recording_began():
    engine = SimpleNamespace(late_ticks=40)
    recorder = SimpleNamespace(fps=30, dropped=0)
    session = RecordingSession(engine, [("horizontal", recorder)])
    assert session.missed == 0 and session.missed_share() == 0.0
    engine.late_ticks = 340
    session.started_at -= 20  # 20 s in: 600 frames due
    assert session.missed == 300 and session.dropped == 0
    assert 0.49 < session.missed_share() < 0.51
    engine.late_ticks = 10  # the engine was started again: never below zero
    assert session.missed == 0


def test_an_engine_without_the_count_reads_as_none_missed():
    session = RecordingSession(SimpleNamespace(), [("horizontal", SimpleNamespace(fps=60, dropped=2))])
    assert session.missed == 0 and session.missed_share() == 0.0 and session.dropped == 2
