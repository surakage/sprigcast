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
