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
    assert not w.export_button.isEnabled() and w.length_words.text() == "End Before Start"
    w.end_slider.setValue(5)
    assert w.export_button.isEnabled() and w.length_words.text() == "0:01"
    _wait(app, lambda: w._picture_job is None, 10)
    assert w.picture.image is not None, "the picture at the start shows"
    w._shape_picked("vertical")
    assert w.layout_editor.isVisibleTo(w) and not w.picture.isVisibleTo(w)
    assert w.layout_editor.image is not None, "the boxes sit on the same picture"
    w._shape_picked("horizontal")
    assert not w.layout_editor.isVisibleTo(w)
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
    assert w.made is None and w.export_button.text() == "Export Clip" and w.export_button.isEnabled()
    assert w.start_slider.isEnabled()


def test_layouts_move_resize_and_export_a_round_cam_clip(app, tmp_path):
    from PySide6.QtCore import QPointF, QRectF

    from sprigcast.app.trim_window import TrimWindow

    src = _video(tmp_path / "Game.mp4", 2)
    host = QWidget()
    host._saved_note = lambda *a, **k: None
    w = TrimWindow(src, host)
    editor = w.layout_editor
    w.shape.set_value("vertical")
    w._shape_picked("vertical")
    assert editor.layout_dict() == {"kind": "full", "game": editor.layout_dict()["game"]}
    x, y, gw, gh = editor.layout_dict()["game"]
    assert gh == 1.0 and gw == pytest.approx(9 / 16 * 9 / 16, abs=1e-3) and x == pytest.approx((1 - gw) / 2, abs=1e-3)

    editor.set_kind("round")
    shown = editor.layout_dict()
    assert shown["kind"] == "round" and shown["cam"] == (0.5, 0.2, 0.44)
    # the game box moves inside the picture, never past its edge
    editor.source._set_box("game", editor.source.box("game").translated(-500, 0))
    assert editor.layout_dict()["game"][0] == 0.0
    # the cam on the phone moves and resizes, and stays on the phone
    phone = editor.phone
    cam = phone.cam_rect()
    phone._set_cam(QRectF(cam.x(), phone.screen().bottom() - cam.height() - 10, cam.width(), cam.height()))
    assert editor.layout_dict()["cam"][1] > 0.7
    phone._set_cam(QRectF(phone.cam_rect().topLeft(), phone.cam_rect().size() * 1.3))
    assert editor.layout_dict()["cam"][2] == pytest.approx(0.44 * 1.3, abs=0.01)
    phone._set_cam(QRectF(QPointF(-50, -50), phone.cam_rect().size()))
    cx, cy, size = editor.layout_dict()["cam"]
    assert cx - size / 2 >= -1e-3 and cy >= 0

    w._export_or_stop()
    _wait(app, lambda: w._job is None, 60)
    assert w.made is not None and w.made.is_file()
    with av.open(str(w.made)) as f:
        video = f.streams.video[0]
        assert (video.width, video.height) == (720, 1280)


def test_strip_boxes_whole_and_play_clip(app, tmp_path):
    """(Petal's Build pop-ups s16) The film strip's handles and the Start / End boxes move the times; Whole Recording
    puts them back; Play Clip plays from the start and ends by itself."""
    from sprigcast.app.trim_window import TrimWindow, parse_clock

    assert (parse_clock("1:41"), parse_clock("1:02:03"), parse_clock("7"), parse_clock("x")) == (101, 3723, 7, None)
    src = _video(tmp_path / "Clip.mp4")
    w = TrimWindow(src)
    w.strip.moved.emit("start", 2.2)
    w.strip.moved.emit("end", 4.0)
    assert w.times() == (2.0, 4.0) and w.start_box.text() == "0:02" and w.strip.start == 2.0
    w.end_box.setText("0:05")
    w.end_box.editingFinished.emit()
    assert w.times()[1] == 5.0
    w.start_box.setText("nonsense")
    w.start_box.editingFinished.emit()
    assert w.times()[0] == 2.0 and w.start_box.text() == "0:02"
    w._whole()
    assert w.times() == (0.0, w.length)
    _wait(app, lambda: all(p is not None for p in w.strip.pictures), 20)
    w.end_slider.setValue(1)
    w._play_or_stop()
    assert w.play_button.text() == "Stop"
    _wait(app, lambda: w._play_stop is None, 10)
    assert w.play_button.text() == "Play Clip" and w.strip.play > 0


def test_the_picture_is_the_one_at_the_time_asked_not_the_keyframe_before(app, tmp_path):
    """(Dew, 0.7 test build 4) the Record menu's Last Recording was black: the seek landed on the file's first
    keyframe, black before the garden drew, and that frame was shown instead of the one 2 s in."""
    from sprigcast.app.trim_window import frame_at

    path = tmp_path / "black-start.mp4"
    out = av.open(str(path), "w")
    stream = out.add_stream("libx264" if "libx264" in av.codecs_available else "mpeg4", rate=30)
    stream.width, stream.height, stream.pix_fmt = 320, 180, "yuv420p"
    stream.codec_context.gop_size = 300  # one keyframe, at the start
    for i in range(120):
        picture = np.full((180, 320, 3), 0 if i < 30 else 200, np.uint8)
        for packet in stream.encode(av.VideoFrame.from_ndarray(picture, format="rgb24")):
            out.mux(packet)
    for packet in stream.encode():
        out.mux(packet)
    out.close()
    image = frame_at(path, 2.0, (160, 90))
    assert image is not None and image.pixelColor(80, 45).lightness() > 150
