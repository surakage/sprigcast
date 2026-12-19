"""Pictures are read through Python's own file reads, and a picture iCloud hasn't downloaded yet is never opened on
the window thread (Maple, Mac build 21, 2026-12-19: a worker's QImageReader.size() sat in open() for 3.5 minutes
holding Python's lock, and the whole window froze)."""

import builtins
import threading

import numpy as np
import pytest
from PySide6.QtGui import QImage, QColor

from sprigcast.sources import image


@pytest.fixture
def picture(tmp_path):
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.instance() or QGuiApplication([])
    path = tmp_path / "background.png"
    out = QImage(40, 20, QImage.Format.Format_RGBA8888)
    out.fill(QColor(10, 200, 30, 255))
    assert out.save(str(path))
    return path


def test_size_and_pixels_come_from_bytes_python_read(picture, monkeypatch):
    opened = []
    real = builtins.open

    def spy(file, *a, **k):
        opened.append(str(file))
        return real(file, *a, **k)

    monkeypatch.setattr(builtins, "open", spy)
    assert image.image_size(picture) == (40, 20)
    pixels = image.load_rgba(picture)
    assert pixels.shape == (20, 40, 4)
    assert tuple(pixels[5, 5]) == (10, 200, 30, 255)
    assert opened.count(str(picture)) >= 2  # read by Python, which lets go of the lock while it waits


def test_a_picture_still_downloading_is_not_opened_on_the_window_thread(picture, monkeypatch, caplog):
    monkeypatch.setattr(image, "not_here_yet", lambda path: True)
    monkeypatch.setattr(image, "_bytes", lambda *a, **k: pytest.fail("opened on the window thread"))
    caplog.set_level("INFO")
    assert image.image_size(picture) is None
    assert "still downloading from iCloud" in caplog.text


def test_a_worker_still_reads_it(picture, monkeypatch):
    monkeypatch.setattr(image, "not_here_yet", lambda path: True)
    got = []
    worker = threading.Thread(target=lambda: got.append(image.image_size(picture)))
    worker.start()
    worker.join(10)
    assert got == [(40, 20)]


def test_a_placeholder_is_told_by_its_flag(tmp_path, monkeypatch):
    path = tmp_path / "x.png"
    path.write_bytes(b"x")

    class Stat:
        st_flags = image._DATALESS

    monkeypatch.setattr(type(path), "stat", lambda self, **k: Stat())
    assert image.not_here_yet(path)


def test_a_missing_file_is_none(tmp_path):
    assert image.image_size(tmp_path / "gone.png") is None
    assert image.load_rgba(tmp_path / "gone.png") is None
