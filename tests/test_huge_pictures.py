"""A huge picture is held at a size a PC can carry (a 12,000 x 12,000 PNG took 1.9 GB and got SprigCast ended
for memory on a 2.3 GB PC; sim PC, 2026-11-28)."""
import logging

import numpy as np
import pytest
from PySide6.QtGui import QColor, QImage

from sprigcast.sources import image


def _picture(path, width, height, fmt="PNG"):
    picture = QImage(width, height, QImage.Format.Format_RGB32)
    picture.fill(QColor(20, 200, 90))
    assert picture.save(str(path), fmt)
    return path


def test_fit_pixels_keeps_the_shape():
    assert image.fit_pixels(1920, 1080) == (1920, 1080)
    assert image.fit_pixels(4096, 4096) == (4096, 4096)
    w, h = image.fit_pixels(12000, 6000)
    assert w * h <= image.MOST_PIXELS and abs(w / h - 2.0) < 0.01 and w * h > 0.99 * image.MOST_PIXELS
    assert image.fit_pixels(0, 0) == (0, 0)


@pytest.mark.parametrize("fmt", ["PNG", "JPG"])
def test_a_large_picture_is_read_smaller_and_keeps_its_place(tmp_path, monkeypatch, fmt):
    monkeypatch.setattr(image, "MOST_PIXELS", 200 * 100)
    monkeypatch.setattr(image, "DECODE_ASIDE", False)
    path = _picture(tmp_path / f"wide.{fmt.lower()}", 800, 400, fmt)
    frame = image.load_rgba(path)
    assert frame.shape == (100, 200, 4)
    assert abs(int(frame[50, 100, 1]) - 200) <= 4 and frame[50, 100, 3] == 255
    source = image.ImageSource("image-1", {"path": str(path)})
    assert source.size == (800, 400)
    assert source.video_frame().shape == (100, 200, 4)
    assert source.size == (800, 400)  # its own size still: the bloom's layout doesn't move
    small = _picture(tmp_path / f"small.{fmt.lower()}", 120, 60, fmt)
    source.update({"path": str(small)})
    assert source.video_frame().shape == (60, 120, 4) and source.size == (120, 60)


def test_a_picture_too_large_to_read_is_refused_and_said_once(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(image, "REFUSE_PIXELS", 300 * 300)
    monkeypatch.setattr(image, "DECODE_ASIDE", False)
    monkeypatch.setattr(image, "_refused", set())
    path = _picture(tmp_path / "huge.png", 400, 400)
    with caplog.at_level(logging.WARNING, logger="sprigcast.sources.image"):
        assert image.load_rgba(path) is None
        assert image.load_rgba(path) is None
    assert caplog.text.count("too large to load") == 1 and "huge.png is 400 x 400" in caplog.text
    source = image.ImageSource("image-2", {"path": str(path)})
    frame = source.video_frame()
    assert frame.shape[:2] == image._MISSING[::-1] and isinstance(frame, np.ndarray)


def test_a_picture_that_cant_be_shown_says_why_in_its_state_and_the_log(tmp_path, monkeypatch, caplog):
    """The checker pattern with state "ok" and nothing in the log said nothing (sim PC, 2026-11-28)."""
    monkeypatch.setattr(image, "REFUSE_PIXELS", 300 * 300)
    monkeypatch.setattr(image, "DECODE_ASIDE", False)
    monkeypatch.setattr(image, "_refused", set())
    monkeypatch.setattr(image, "_missing_said", set())
    path = _picture(tmp_path / "huge.png", 400, 400)
    with caplog.at_level(logging.WARNING, logger="sprigcast.sources.image"):
        source = image.ImageSource("image-3", {"path": str(path)})
        source.video_frame()
        assert source.status.startswith("too large to load (400 x 400)")
        gone = image.ImageSource("image-4", {"path": str(tmp_path / "gone.png")})
        gone.video_frame()
        assert gone.status == "file not found"
        gone.wake()
        gone.video_frame()  # said once
    assert caplog.text.count("picture source image-3 shows the missing-picture pattern: too large") == 1
    assert caplog.text.count("picture source image-4") == 1
    small = image.ImageSource("image-5", {"path": str(_picture(tmp_path / "small.png", 40, 30))})
    small.video_frame()
    assert small.status == "ok"
