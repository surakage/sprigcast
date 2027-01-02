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
    monkeypatch.setattr(w, "_edit_source_settings", lambda *a, **k: True)  # + Add opens its settings now (C3)
    try:
        w.selected_scene_id = "a"
        w._refresh_all()
        w._add_new("text", "Text")
        for _ in range(3):
            QApplication.processEvents()
        bloom = col.scene("a")
        sprig = bloom.items[-1].source
        assert [i.source for i in bloom.items] == ["bg", sprig]
        if w._scene().kind != "part":  # (3302, Dew C2) the bloom stays in the preview: open the sprig's own editor
            w.last_bloom_id = "a"
            w.selected_scene_id = col.part_of(col.source(sprig)).id
            w._refresh_all()
            for _ in range(3):
                QApplication.processEvents()
            w.source_list.setCurrentRow(0)
            QApplication.processEvents()
        assert w._scene().kind == "part", w._scene().kind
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
