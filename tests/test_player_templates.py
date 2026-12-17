"""(user 2026-12-17 "show a sample of the clips and video request actual box maybe the green template") the Video
Requests player (a web page that draws nothing until a request plays) shows a green template in its own box in Build
while its Now Playing card is idle, and nothing once a request plays."""

from PySide6.QtWidgets import QApplication


def _window(card_status: str):
    from types import SimpleNamespace

    from sprigcast.app.main_window import MainWindow
    from sprigcast.core.scene import SourceConfig

    w = MainWindow.__new__(MainWindow)
    w.collection = SimpleNamespace(sources=[
        SourceConfig(id="vr", kind="video_requests", name="Video Requests", settings={"player": "page"}),
        SourceConfig(id="page", kind="browser", name="Video Requests player", settings={"width": 1280, "height": 720}),
    ])
    w.source_statuses = {"vr": card_status, "page": "ok"}
    w.source_idle = frozenset({"vr"}) if card_status == "idle" else frozenset()
    w._build_drawn_sources = lambda: {"vr", "page"}
    return w


def test_the_player_shows_its_green_template_while_nothing_plays():
    QApplication.instance() or QApplication([])
    samples = _window("idle")._idle_samples()
    picture, name = samples["page"]
    assert picture is not None and abs(picture.width() / picture.height() - 16 / 9) < 0.02
    assert picture.pixelColor(4, 4).green() > picture.pixelColor(4, 4).red()  # green, see-through
    assert name == "Video Requests player"


def test_no_template_once_a_request_plays():
    QApplication.instance() or QApplication([])
    assert "page" not in _window("ok")._idle_samples()
