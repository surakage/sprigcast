"""(Mikedog151, build 20) looking for a file in the system's picker isn't the window holding."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


def test_a_file_picker_counts_as_waiting_on_the_streamer(monkeypatch):
    from PySide6.QtWidgets import QApplication, QFileDialog

    QApplication.instance() or QApplication([])
    from sprigcast.app import file_pick
    from sprigcast.core import pacing

    seen = []
    monkeypatch.setattr(QFileDialog, "getOpenFileName",
                        staticmethod(lambda *a, **k: (seen.append(pacing._ui.get("asking", 0)), ("", ""))[1]))
    file_pick.quiet_file_pickers()
    file_pick.quiet_file_pickers()  # once is enough: a second call doesn't wrap it again
    assert QFileDialog.getOpenFileName(None, "Choose") == ("", "")
    assert seen == [1] and pacing._ui.get("asking", 0) == 0
