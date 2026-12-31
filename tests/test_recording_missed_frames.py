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


def test_the_shared_recording_counts_them_too():
    """Recordings run through SharedRecording: build 18 still said only "100 frames dropped" for a file that was
    364 frames short, because the counts had gone on the session class that isn't used (sim PC, 2026-11-28)."""
    from pathlib import Path

    from sprigcast.output.shared import SharedRecording

    engine = SimpleNamespace(late_ticks=5)
    encoder = SimpleNamespace(fps=30, dropped=7, eased=3, gaps=1, error=None)
    session = SharedRecording(SimpleNamespace(engine=engine), [("horizontal", encoder)], [Path("a.mkv")])
    assert (session.dropped, session.eased, session.missed) == (0, 0, 0)
    session.started_at -= 46
    encoder.dropped, encoder.eased, encoder.gaps, engine.late_ticks = 107, 153, 115, 65
    assert (session.dropped, session.eased, session.missed) == (100, 264, 60)
    assert 0.25 < session.short_share() < 0.28  # 364 of about 1,380
    assert 0.04 < session.missed_share() < 0.05


def test_the_start_line_names_the_encoder_used_and_its_own_preset():
    from sprigcast.app.main_window import recording_start_words
    from sprigcast.core.scene import EncoderSettings

    settings = SimpleNamespace(bitrate_kbps=8000, container="mkv", short_side=480,
                               encoder=EncoderSettings(rate_control="vbr", preset="p2", x264_preset="superfast"))
    cpu = SimpleNamespace(recorders=[("horizontal", SimpleNamespace(codec="libx264"))])
    words = recording_start_words(cpu, settings)
    assert "preset superfast" in words and "p2" not in words and "about 8000 kbps, mkv, size 480p" in words
    card = SimpleNamespace(recorders=[("horizontal", SimpleNamespace(codec="h264_nvenc"))])
    assert "preset p2" in recording_start_words(card, settings)
    # The bitrate as it really is: an average with a peak, a fixed one, or none (Dew, 0.7 build 14)
    assert recording_start_words(card, settings).startswith("about 8000 kbps (peaks to 12000), mkv")
    for control, said in (("cbr", "8000 kbps, mkv"), ("cqp", "constant quality 20, mkv")):
        other = SimpleNamespace(**{**vars(settings), "encoder": EncoderSettings(rate_control=control, cq_level=20)})
        assert recording_start_words(card, other).startswith(said)
    assert "encoder unknown" in recording_start_words(SimpleNamespace(recorders=[]), settings)
    # The files' real sizes, and the canvas's own when the file is smaller (Dew, build 20: "size canvas" for 720p files).
    both = SimpleNamespace(recorders=[
        ("horizontal", SimpleNamespace(codec="h264_nvenc", width=1920, height=1080, out_width=1280, out_height=720)),
        ("vertical", SimpleNamespace(codec="h264_nvenc", width=720, height=1280, out_width=720, out_height=1280))])
    assert "size 1280x720 (canvas 1920x1080) and 720x1280, encoder" in recording_start_words(both, settings)
    # A shared encoder's tracks also hold the Clips mix; the line counts what the file keeps (Dew, 0.7 build 11).
    shared = SimpleNamespace(recorders=[("horizontal", SimpleNamespace(
        codec="h264_nvenc", encoder=SimpleNamespace(audio_kbps=192), tracks=("recording", "voice", "clips"),
        file_tracks=("recording", "voice")))])
    assert "sound 192 kbps x 2 tracks" in recording_start_words(shared, settings)
    # "Same as the stream": the stream's own bitrate, not the recording's (Dew, 0.7 build 12)
    lent = SimpleNamespace(codec="h264_nvenc", bitrate_kbps=7500)
    live = SimpleNamespace(recorders=[("horizontal", lent)], borrowed={"horizontal": lent})
    assert recording_start_words(live, settings).startswith("the stream's 7500 kbps, mkv")
    # ...and the stream's settings: it said "vbr, preset p5" of a cbr encoder (Dew, 0.7 build 13)
    assert recording_start_words(live, settings).endswith("encoder NVENC (the stream's settings)")


def test_a_recording_missing_frames_says_so_once_over_the_window(monkeypatch):
    """In Build only the timer showed while 28% of a recording went missing (sim PC, 2026-11-28)."""
    pytest = __import__("pytest")
    pytest.importorskip("PySide6.QtWidgets")
    import types

    from sprigcast.app import main_window

    said, side = [], []
    recorder = types.SimpleNamespace(codec="libx264")
    session = types.SimpleNamespace(errors=[], elapsed=47.0, recorders=[("horizontal", recorder)], dropped=71,
                                    eased=322, missed=376, short_share=lambda: 0.28, missed_share=lambda: 0.27)
    w = types.SimpleNamespace(
        recording=session, _space_watch=None,
        live_panel=types.SimpleNamespace(set_recording=lambda text: None),
        mode_clock=types.SimpleNamespace(setToolTip=lambda text: None),
        _side_status=lambda *a: side.append(a), _warn_note=lambda text, ms: said.append(text))
    main_window.MainWindow._refresh_recording_status(w)
    main_window.MainWindow._refresh_recording_status(w)
    assert len(said) == 1 and "393 frames left out" in said[0] and "376 frames not drawn in time" in said[0]
    assert len(side) == 2 and side[0][3] is True
    w.recording = types.SimpleNamespace(**{**vars(session), "short_share": lambda: 0.0, "missed_share": lambda: 0.0,
                                           "dropped": 0})
    main_window.MainWindow._refresh_recording_status(w)
    assert len(said) == 1  # a recording that keeps up says nothing
    # Nothing at all reaches the file: not "your PC is behind, pick a smaller size" (sim PC, 2026-11-28).
    w.recording = types.SimpleNamespace(**{**vars(session), "wrote_nothing": lambda: True})
    main_window.MainWindow._refresh_recording_status(w)
    assert len(said) == 2 and said[1].startswith("This recording is getting no picture, so nothing is being saved.")


def test_a_recording_that_gets_no_picture_tells_the_streamer_once(monkeypatch):
    """Ten minutes of a recording wrote nothing; the timer counted and only the log said so (sim PC, 2026-11-28)."""
    pytest = __import__("pytest")
    pytest.importorskip("PySide6.QtWidgets")
    import types

    from sprigcast.app import main_window

    said, refreshed = [], []
    whys = iter(["no frames arrive", "no frames arrive (still, after 12 s)", "no frames arrive (still, after 22 s)"])
    enc = types.SimpleNamespace(encode_seconds=0.0, stalls=1, check_flow=lambda now: next(whys),
                                path=types.SimpleNamespace(name="replay-horizontal.mkv"))
    w = types.SimpleNamespace(recording=types.SimpleNamespace(recorders=[("horizontal", enc)]), replay=None,
                              engine=types.SimpleNamespace(refresh_outputs=lambda: refreshed.append(1)),
                              _warn_note=lambda text, ms: said.append(text))
    w._say_no_frames = lambda *a: main_window.MainWindow._say_no_frames(w, *a)
    main_window.MainWindow._watch_flow(w, None)
    assert said == [] and len(refreshed) == 1  # the first try to put it right comes first
    main_window.MainWindow._watch_flow(w, None)
    main_window.MainWindow._watch_flow(w, None)
    assert len(said) == 1 and said[0].startswith("Your recording is getting no picture (nothing is being saved).")


def test_the_missing_share_comes_from_what_was_really_written():
    """A stop line said "39% of the recording is missing" for a file holding 423 of about 2,760 frames: the counts
    overlap and each misses some, so the share is taken from the frames written (sim PC, 2026-11-28)."""
    from pathlib import Path

    from sprigcast.output.shared import SharedRecording

    encoder = SimpleNamespace(fps=60, dropped=0, eased=0, gaps=0, error=None, frames=500)  # (already running: clips)
    session = SharedRecording(SimpleNamespace(engine=SimpleNamespace(late_ticks=0)), [("horizontal", encoder)],
                              [Path("a.mkv")])
    session.started_at -= 46
    encoder.frames, encoder.dropped, encoder.eased = 923, 97, 1002
    assert 0.39 < session.short_share() < 0.41  # what the old line said
    assert 0.84 < session.missing_share() < 0.86  # what the file is really short of
    encoder.frames = 500 + 46 * 60 + 30
    assert session.missing_share() == 0.0
    assert not session.wrote_nothing()
    encoder.frames = 500  # nothing since it began
    assert session.wrote_nothing() and session.missing_share() == 1.0


def test_a_recording_started_before_the_restart_is_told_the_new_canvas_waits(monkeypatch):
    pytest = __import__("pytest")
    pytest.importorskip("PySide6.QtWidgets")
    import types

    from sprigcast.app import main_window, settings_window

    said = []
    w = types.SimpleNamespace(_warn_note=lambda text, ms: said.append(text))
    monkeypatch.setattr(settings_window, "pending_video", lambda: {})
    main_window.MainWindow._remind_pending_video(w, "recording")
    assert said == []
    monkeypatch.setattr(settings_window, "pending_video", lambda: {"horizontal": {"fps": 30}})
    main_window.MainWindow._remind_pending_video(w, "recording")
    assert len(said) == 1 and said[0].startswith("Your new canvas settings start after a restart (this recording")


def test_the_start_line_says_the_sound_bitrate_asked():
    # (Dew, 0.7 build 3 PC) Music Mode's 320 kbps couldn't be checked: no line said what the sound was set to
    from sprigcast.app.main_window import recording_start_words
    from sprigcast.core.scene import EncoderSettings

    settings = SimpleNamespace(bitrate_kbps=8000, container="mkv", short_side=0, encoder=EncoderSettings())
    music = EncoderSettings(audio_kbps=320)
    one = SimpleNamespace(recorders=[("horizontal", SimpleNamespace(codec="h264_nvenc", encoder=music,
                                                                    tracks=("recording",)))])
    assert recording_start_words(one, settings).endswith(", sound 320 kbps")
    two = SimpleNamespace(recorders=[
        ("horizontal", SimpleNamespace(codec="h264_nvenc", encoder=music, tracks=("recording", "mic"))),
        ("vertical", SimpleNamespace(codec="h264_nvenc", encoder=music, tracks=("recording", "mic")))])
    assert recording_start_words(two, settings).endswith(", sound 320 kbps x 2 tracks")


def test_two_frames_in_an_hour_long_recording_are_not_called_a_pc_behind():
    """User's PC, 2026-12-30: "This recording is missing frames (your PC is behind). 2 frames left out" came up 52
    minutes into a recording at 60 fps on both canvases (about 1 in 190,000). A real share still says so."""
    pytest = __import__("pytest")
    pytest.importorskip("PySide6.QtWidgets")
    import types

    from sprigcast.app import main_window

    said = []
    recorders = [("horizontal", types.SimpleNamespace(codec="h264_nvenc", fps=60)),
                 ("vertical", types.SimpleNamespace(codec="h264_nvenc", fps=60))]
    session = types.SimpleNamespace(errors=[], elapsed=3138.0, recorders=recorders, dropped=2, eased=0, missed=0,
                                    short_share=lambda: 2 / 376560, missed_share=lambda: 0.0)
    w = types.SimpleNamespace(
        recording=session, _space_watch=None,
        live_panel=types.SimpleNamespace(set_recording=lambda text: None),
        mode_clock=types.SimpleNamespace(setToolTip=lambda text: None),
        _side_status=lambda *a: None, _warn_note=lambda text, ms: said.append(text))
    main_window.MainWindow._refresh_recording_status(w)
    assert said == []
    # 3 frames 48 s in (1 in 1,900): still nothing
    w.recording = types.SimpleNamespace(**{**vars(session), "elapsed": 48.0, "dropped": 3,
                                           "short_share": lambda: 3 / 5760})
    main_window.MainWindow._refresh_recording_status(w)
    assert said == []
    # 2% of the file dropped by the encoder: said, once
    w.recording = types.SimpleNamespace(**{**vars(session), "elapsed": 60.0, "dropped": 150,
                                           "short_share": lambda: 150 / 7200})
    main_window.MainWindow._refresh_recording_status(w)
    assert len(said) == 1 and "150 frames left out" in said[0]


def test_time_the_computer_stood_still_isnt_counted_as_missing(monkeypatch):
    """Lichen, build 13 soak: the VM stood still 108 s mid-recording, the stop said 73% missing and the next
    recording was stepped down from 480p 4,000 kbps to 360p 2,500 kbps for good."""
    from pathlib import Path

    from sprigcast.core import pacing
    from sprigcast.output.shared import SharedRecording

    monkeypatch.setattr(pacing, "_stood_still", [12.0])  # earlier in the run: not this recording's
    encoder = SimpleNamespace(fps=30, dropped=0, eased=0, gaps=0, error=None, frames=0)
    session = SharedRecording(SimpleNamespace(engine=SimpleNamespace(late_ticks=0)), [("horizontal", encoder)],
                              [Path("a.mkv")])
    session.started_at -= 148
    pacing.note_stall(108_000)
    encoder.frames = 40 * 30  # every frame of the 40 s it could run
    assert 107.9 < session.stood_still < 108.1
    assert session.missing_share() < 0.01
    assert session.missing_share() < 0.25  # (main_window.RECORD_STEP_DOWN: no step down)


def test_frames_missed_as_a_recording_starts_arent_called_a_slow_computer():
    """User's PC, build 16: 58 frames in the first second of going live, 1 in the other 570 s; at 10 s it said "your PC
    is behind" and to pick a smaller size."""
    __import__("pytest").importorskip("PySide6.QtWidgets")
    import types

    from sprigcast.app import main_window

    said = []
    session = types.SimpleNamespace(errors=[], recorders=[("horizontal", types.SimpleNamespace(codec="x", fps=60))],
                                    dropped=0, eased=0, short_share=lambda: 0.0)
    session.missed_share = lambda: session.missed / (session.elapsed * 60)
    w = types.SimpleNamespace(
        recording=session, _space_watch=None, live_panel=types.SimpleNamespace(set_recording=lambda text: None),
        mode_clock=types.SimpleNamespace(setToolTip=lambda text: None),
        _side_status=lambda *a: None, _warn_note=lambda text, ms: said.append(text))
    for session.elapsed, session.missed in ((1.0, 20), (3.5, 58), (10.2, 58), (11.2, 59)):
        main_window.MainWindow._refresh_recording_status(w)
    assert said == []
    session.elapsed, session.missed = 20.0, 158  # and one that goes on missing them is told, with those only
    main_window.MainWindow._refresh_recording_status(w)
    assert len(said) == 1 and "100 frames not drawn in time" in said[0]
