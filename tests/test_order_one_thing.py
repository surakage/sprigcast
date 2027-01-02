"""(Dew, build 18, C9) Order's moves on the one thing of a one-thing sprig, picked in its own editor as after + Add:
its sprig moves in the bloom it came from (Send to Back did nothing there)."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_add_menu import _window  # noqa: E402


def test_send_to_back_moves_its_sprig_in_the_bloom(tmp_path, monkeypatch, caplog):
    from PySide6.QtWidgets import QApplication

    col, w = _window(tmp_path, monkeypatch)
    try:
        w.selected_scene_id = "a"
        w._refresh_all()
        w._add_new("text", "Text")
        for _ in range(3):
            QApplication.processEvents()
        bloom = col.scene("a")
        sprig = bloom.items[-1].source
        assert w._scene().kind == "part" and [i.source for i in bloom.items] == ["bg", sprig]
        caplog.set_level("INFO")
        w.item_actions["back"].trigger()
        assert [i.source for i in bloom.items] == [sprig, "bg"]
        assert "went to the back of a (its one-thing sprig" in caplog.text
        w.item_actions["front"].trigger()
        assert [i.source for i in bloom.items] == ["bg", sprig]
        w._move_item(-1)
        assert [i.source for i in bloom.items] == [sprig, "bg"]
    finally:
        w.close()
