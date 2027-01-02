"""(Dew, build 18, G2) the Video sprig's settings opened low over the Sound panel with its More row cut: Qt centered it
at 130 px tall and it grew to 362 px a moment later, down from there."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tests.test_add_menu import _window  # noqa: E402


def test_a_pop_up_that_grows_as_it_opens_stays_in_the_middle(tmp_path, monkeypatch):
    from sprigcast.app.media_dialog import MediaDialog
    from sprigcast.app.modal import modal

    _col, w = _window(tmp_path, monkeypatch)
    app = QApplication.instance()
    w.resize(1280, 800)
    w.move(0, 0)
    w.show()
    app.processEvents()
    d = MediaDialog("Video", {"path": ""}, w, only=None, blooms=[], hotkey="", sound_blooms=[],
                    on_media=lambda *a: None)
    seen = []
    QTimer.singleShot(300, lambda: (seen.append(d.frameGeometry()), d.reject()))
    modal(d)
    room = d.screen().availableGeometry()
    box = seen[0]
    assert box.height() > 200, "it filled in"
    assert box.bottom() <= room.bottom() and box.top() >= room.top()
    middle = min(w.frameGeometry().center().y(), room.center().y())
    assert abs(box.center().y() - middle) <= 40, (box, middle)
