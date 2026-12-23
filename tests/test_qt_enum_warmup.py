"""(Thyme's plugin scan 2026-12-23) PySide sets up a class's enums the first time one is read; two threads doing
that at once crashed the app (a plugin's Preview sample on the window thread while its card painted on the
pictures worker). The window thread reads them first."""

from __future__ import annotations


def test_painting_enums_are_set_up_before_any_worker_paints(monkeypatch):
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "_warmed", False)
    monkeypatch.setattr(workers, "_pictures", None)
    calls = []
    real = workers.warm_qt_enums
    monkeypatch.setattr(workers, "warm_qt_enums", lambda: calls.append(1) or real())
    workers.picture(lambda: None).result(timeout=5)
    assert calls == [1]  # the lane's first job, asked from the window thread, warms first
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage

    assert Qt.PenStyle.SolidLine is not None and QImage.Format.Format_ARGB32_Premultiplied is not None


def test_the_app_warms_them_at_start():
    from pathlib import Path

    text = (Path(__file__).parents[1] / "src" / "sprigcast" / "app" / "main.py").read_text(encoding="utf-8")
    assert "warm_qt_enums()" in text
