"""Row 119 (sim PC, build 25): a recording cut by a hard kill or a full disk before its first frame was left as
an 875-byte file holding only its header, which nothing can open. At the next start it is removed; a cut
recording with pictures in it is kept."""

from PySide6.QtCore import QSettings

from sprigcast.output import recorder


def test_a_header_only_recording_left_by_a_crash_is_removed_and_one_with_pictures_kept(tmp_path):
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    empty, kept = tmp_path / "empty.mkv", tmp_path / "kept.mkv"
    empty.write_bytes(b"\x1a\x45\xdf\xa3" + b"\0" * 871)
    kept.write_bytes(b"\0" * 200_000)
    for path in (empty, kept):
        recorder.note_unfinished(path, True, settings)
    assert recorder.tidy_unfinished(settings) == 1
    assert not empty.exists() and kept.exists()
    assert recorder.tidy_unfinished(settings) == 0  # remembered once only


def test_a_recording_that_closed_is_forgotten(tmp_path):
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    small = tmp_path / "short.mkv"
    small.write_bytes(b"\0" * 875)
    recorder.note_unfinished(small, True, settings)
    recorder.note_unfinished(small, False, settings)
    assert recorder.tidy_unfinished(settings) == 0 and small.exists()


def test_a_recording_that_fails_before_its_first_frame_leaves_no_file(tmp_path, monkeypatch):
    path = tmp_path / "full.mkv"

    class Failing(recorder.Recorder):
        def _session(self):
            path.write_bytes(b"\0" * 875)
            raise OSError(28, "No space left on device")

    rec = Failing.__new__(Failing)
    rec.path, rec.error = path, None
    rec._run()
    assert "No space" in rec.error and not path.exists()
    assert recorder.tidy_unfinished() == 0


def test_streams_and_the_replay_buffer_are_not_tracked():
    from sprigcast.output.replay import ReplayBuffer
    from sprigcast.output.stream import Streamer

    assert recorder.Recorder.file_kept and not Streamer.file_kept and not ReplayBuffer.file_kept


def test_a_recording_stopped_before_its_first_frame_reached_the_disk_leaves_no_file(tmp_path):
    """Dew, build 26 (40 MB drive): "drive is almost full" stopped the recording 15 s in, before anything but the
    header was written, and the unreadable 875-byte file stayed. A short recording that holds a picture is kept."""
    import av
    import numpy as np

    path = tmp_path / "full.mkv"

    class Stopped(recorder.Recorder):
        def _session(self):
            path.write_bytes(b"\x1a\x45\xdf\xa3" + b"\0" * 871)

    rec = Stopped.__new__(Stopped)
    rec.path, rec.error = path, None
    rec._run()
    assert rec.error is None and not path.exists()

    short = tmp_path / "short.mkv"
    with av.open(str(short), "w") as out:  # one tiny frame: a few hundred bytes, and it plays
        stream = out.add_stream("ffv1", rate=30)
        stream.width = stream.height = 16
        stream.pix_fmt = "yuv420p"
        frame = av.VideoFrame.from_ndarray(np.zeros((16, 16, 3), np.uint8), format="rgb24")
        for packet in stream.encode(frame):
            out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    assert short.stat().st_size < recorder.EMPTY_BYTES

    class Short(recorder.Recorder):
        def _session(self):
            pass

    rec = Short.__new__(Short)
    rec.path, rec.error = short, None
    rec._run()
    assert short.exists()


def test_a_recording_being_written_is_on_disk_at_once(tmp_path):
    """Row 119, build 28 cloud sim: hard-killed 14 s into a recording, the next start found nothing to tidy, since
    the note was still only in memory. It is in the file straight away now."""
    ini = str(tmp_path / "s.ini")
    path = tmp_path / "cut.mkv"
    running = QSettings(ini, QSettings.Format.IniFormat)  # still open, as in the app when it's killed
    recorder.note_unfinished(path, True, running)
    on_disk = (tmp_path / "s.ini").read_text(encoding="utf-8") if (tmp_path / "s.ini").exists() else ""
    assert "cut.mkv" in on_disk


def _tap():
    from sprigcast.output.shared import FileTap

    class Tap(FileTap):
        def _ask(self, job, wait=True):
            return job()

    tap = Tap()
    tap._init_file_tap(("audio",))
    return tap


def test_recordings_through_the_shared_encoders_are_noted_and_tidied(tmp_path):
    """Dew, build 29 (cloud sim): the app records through the shared encoders (output/shared.py), which never
    noted or tidied a file, so a full disk or a hard kill still left the 875-byte file. Noted on disk as it
    starts, a header-only file removed when it closes, and forgotten once closed."""
    path = tmp_path / "horizontal.mkv"
    killed = _tap()
    killed.start_file(path)
    path.write_bytes(b"\0" * 875)
    assert recorder.tidy_unfinished() == 1 and not path.exists()  # the next start after a hard kill

    full = _tap()
    full.start_file(path)
    path.write_bytes(b"\0" * 875)
    full.file_error = "No space left on device"
    full._close_file()
    assert not path.exists()
    assert recorder.tidy_unfinished() == 0


def test_a_shared_recording_with_pictures_is_kept(tmp_path):
    path = tmp_path / "kept.mkv"
    tap = _tap()
    tap.start_file(path)
    path.write_bytes(b"\0" * 200_000)
    tap._close_file()
    assert path.exists() and recorder.tidy_unfinished() == 0
