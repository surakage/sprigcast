"""(user 2027-01-01) a red dot on SprigCast's taskbar icon while live or recording."""
import logging
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _base():
    from PySide6.QtGui import QColor, QIcon, QPixmap

    picture = QPixmap(64, 64)
    picture.fill(QColor("#1b3a2a"))
    return QIcon(picture)


def test_the_dot_is_red_in_the_lower_right_at_every_size():
    _app()
    from PySide6.QtGui import QColor

    from sprigcast.app.task_dot import RED, SIZES, dotted

    icon = dotted(_base())
    for side in (16, 32, 64):
        image = icon.pixmap(side, side).toImage()
        side = image.width()
        spot = image.pixelColor(int(side * 0.78), int(side * 0.78))
        assert spot == QColor(RED), (side, spot.name())
        assert image.pixelColor(2, 2) == QColor("#1b3a2a")  # the rest of the icon as it was
    assert len(icon.availableSizes()) >= len([s for s in SIZES if s <= 64])


def test_the_app_icon_gets_the_dot_while_live_or_recording_and_loses_it_after(caplog):
    app = _app()
    from sprigcast.app.task_dot import TaskDot

    base = _base()
    app.setWindowIcon(base)
    dot = TaskDot(app, base)
    with caplog.at_level(logging.INFO):
        dot.show(False, False)
        assert not dot.on and "red dot" not in caplog.text  # nothing changed, nothing done
        dot.show(True, False)
        assert dot.on and app.windowIcon().cacheKey() == dot._dotted.cacheKey()
        dot.show(True, True)  # still on: the same icon, no second line
        dot.show(False, True)
        assert dot.on
        dot.show(False, False)
        assert not dot.on and app.windowIcon().cacheKey() == base.cacheKey()
    assert caplog.text.count("taskbar: the red dot is on (live)") == 1
    assert "taskbar: the red dot is off" in caplog.text


def test_windows_gets_the_taskbar_overlay_and_its_answer_is_logged(monkeypatch, caplog):
    """(Dew, build 18) the log said "on" while the taskbar kept the plain S: a pinned button shows its shortcut's
    icon, so Windows gets its own overlay on the window's button, and what it answered is logged."""
    import logging
    import sys

    from PySide6.QtGui import QIcon, QPixmap
    from PySide6.QtWidgets import QApplication, QWidget

    from sprigcast.app import task_dot

    app = QApplication.instance() or QApplication([])
    base = QPixmap(32, 32)
    base.fill()
    dot = task_dot.TaskDot(app, QIcon(base))
    calls = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(task_dot, "windows_overlay", lambda hwnd, on, words: calls.append((hwnd, on, words)) or 0)
    window = QWidget()
    caplog.set_level(logging.INFO)
    dot.show(True, False, window)
    assert calls == [(int(window.winId()), True, "live")] and "Windows took the red dot's overlay" in caplog.text
    monkeypatch.setattr(task_dot, "windows_overlay", lambda hwnd, on, words: "SetOverlayIcon 0x80004005")
    dot.show(False, False, window)
    assert "Windows said no to the red dot (SetOverlayIcon 0x80004005)" in caplog.text
    picture = task_dot.overlay_picture(32)
    assert picture.toImage().pixelColor(16, 16).name() == task_dot.RED  # the dot alone, whole
