"""(Dew, build 17 live test) the log says when a leaf's box changes size by itself, lightly."""
import logging
import os
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def test_only_a_leaf_whose_own_size_changed_is_told():
    from sprigcast.app.main_window import resized_by_itself

    before = {"cam": (1280, 720), "card": (560, 90), "gone": (10, 10)}
    now = {"cam": (1920, 1080), "card": (560, 90), "new": (300, 200)}
    assert resized_by_itself(before, now) == [("cam", (1280, 720), (1920, 1080))]


def test_the_line_names_the_kind_never_the_leaf_and_waits_between_lines(caplog, monkeypatch):
    from sprigcast.app import main_window as mw

    caplog.set_level(logging.INFO)
    window = types.SimpleNamespace(collection=types.SimpleNamespace(
        sources=[types.SimpleNamespace(id="cam", kind="camera", name="My Secret Cam")]))
    say = mw.MainWindow._say_resized
    say(window, {"cam": (1280, 720)}, {"cam": (1920, 1080)})
    say(window, {"cam": (1920, 1080)}, {"cam": (1280, 720)})  # within RESIZE_SAY_S: not again
    lines = [r.getMessage() for r in caplog.records if "changed size by itself" in r.getMessage()]
    assert lines == ["preview: a camera leaf's box changed size by itself, 1280x720 -> 1920x1080"]
    assert "My Secret Cam" not in caplog.text
