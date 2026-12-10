"""C1 (creator list 2026-12-09): File > Trim and Export, the window over Root's sprigcast.output.trim."""

import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
av = pytest.importorskip("av")
np = pytest.importorskip("numpy")
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _video(path: Path, seconds: int = 6) -> Path:
    out = av.open(str(path), "w")
    stream = out.add_stream("libx264" if "libx264" in av.codecs_available else "mpeg4", rate=30)
    stream.width, stream.height, stream.pix_fmt = 320, 180, "yuv420p"
    for i in range(30 * seconds):
        picture = np.full((180, 320, 3), (i * 3) % 255, np.uint8)
        for packet in stream.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")):
            out.mux(packet)
    for packet in stream.encode():
        out.mux(packet)
    out.close()
    return path


def _wait(app, until, seconds=20.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        app.processEvents()
        time.sleep(0.02)


def test_clock_words():
    from sprigcast.app.trim_window import clock

    assert (clock(7), clock(750), clock(3723)) == ("0:07", "12:30", "1:02:03")


def test_trim_picks_times_and_exports_a_clip_with_a_saved_note(app, tmp_path):
    from sprigcast.app.trim_window import TrimWindow

    src = _video(tmp_path / "Replay.mp4")

    class Window(QWidget):
        said = []

        def _saved_note(self, title, folder=None, **more):
            self.said.append((title, more))

    host = Window()
    w = TrimWindow(src, host)
    assert w.length == pytest.approx(6.0, abs=0.2)
    assert w.times() == (0.0, w.length)
    w.start_slider.setValue(4)
    w.end_slider.setValue(2)
    assert not w.export_button.isEnabled() and "after the start" in w.length_words.text()
    w.end_slider.setValue(5)
    assert w.export_button.isEnabled() and w.length_words.text() == "Clip: 0:01"
    _wait(app, lambda: w._picture_job is None, 10)
    assert w.picture.image is not None, "the picture at the start shows"
    w._shape_picked("vertical")
    assert w.place_row.isVisibleTo(w) and w.picture.strip == 0.5
    w._shape_picked("horizontal")
    w.shape.set_value("horizontal")
    w._export_or_stop()
    assert w.export_button.text() == "Stop"
    _wait(app, lambda: w.made is not None)
    assert w.made is not None and w.made.is_file()
    assert host.said and host.said[0][0] == "Clip saved" and host.said[0][1]["file"] == str(w.made)


def test_stop_cancels_and_the_window_can_try_again(app, tmp_path, monkeypatch):
    from sprigcast.app.trim_window import TrimWindow
    from sprigcast.output import trim

    src = _video(tmp_path / "Rec.mp4", 2)

    def slow(src, start, end, dest=None, progress=None, cancel=None):
        while not cancel():
            time.sleep(0.01)
        raise trim.Cancelled()

    monkeypatch.setattr(trim, "trim_copy", slow)
    w = TrimWindow(src, length=2.0)
    w._export_or_stop()
    w._export_or_stop()  # Stop
    _wait(app, lambda: w._job is None, 5)
    assert w.made is None and w.export_button.text() == "Export" and w.export_button.isEnabled()
    assert w.start_slider.isEnabled()
