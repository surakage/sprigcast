"""+ Add's new thing in a bloom: the bloom and its other sprigs stay in the preview (Dew's overnight list C, build 18,
C2: it turned into an empty checkerboard, the new sprig alone, until a row was clicked)."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from test_add_menu import _window  # noqa: E402

from sprigcast.core.scene import SourceConfig  # noqa: E402


def _turn():
    from PySide6.QtWidgets import QApplication

    for _ in range(4):
        QApplication.processEvents()


def _bloom_shown(w, bloom: str) -> bool:
    """The canvases are on screen (not one sprig's own editor), with this bloom on its canvas."""
    return w.center.currentIndex() == 0 and w._shown_scene("horizontal").id == bloom


@pytest.mark.parametrize("keep", [True, False])
def test_the_bloom_stays_on_screen_while_a_new_thing_is_picked(tmp_path, monkeypatch, caplog, keep):
    col, w = _window(tmp_path, monkeypatch)
    try:
        caplog.set_level("INFO")
        w._set_mode("build")
        w.selected_scene_id = "a"
        w._refresh_all()
        bloom = col.scene("a")
        had, scenes, sources = [i.source for i in bloom.items], len(col.scenes), len(col.sources)
        seen = []

        def settings():
            seen.append((_bloom_shown(w, "a"), w._item().source))
            return keep
        monkeypatch.setattr(w, "_edit_source_settings", settings)
        w._add_new("image", "Picture")
        assert _bloom_shown(w, "a")  # before its settings open
        picture = next(c.id for c in col.sources if c.kind == "image")
        _turn()
        assert seen == [(True, picture)]
        assert _bloom_shown(w, "a") and w.in_place is None and w.engine.editing_part is None  # nothing left dimmed
        assert w.selected_scene_id == "a"
        if keep:
            assert len(bloom.items) == len(had) + 1
            assert w._item() is bloom.items[-1]  # its row is picked, as a click on it does
            assert f"add: {picture} is in; its bloom shows whole again" in caplog.text
        else:
            assert [i.source for i in bloom.items] == had and not any(c.kind == "image" for c in col.sources)
            assert len(col.scenes) == scenes and len(col.sources) == sources  # the empty sprig went too
    finally:
        w.close()


def test_a_thing_added_with_its_settings_ready_shows_in_its_bloom(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch)
    try:
        w._set_mode("build")
        w.selected_scene_id = "a"
        w._refresh_all()
        w._add_item(SourceConfig(id="title", kind="text", name="Title", settings={"text": "hi"}))
        assert _bloom_shown(w, "a") and w._item().source == "title"
        _turn()
        assert _bloom_shown(w, "a") and w.in_place is None and w.selected_scene_id == "a"
        assert w._item() is col.scene("a").items[-1]
    finally:
        w.close()


def test_picking_another_bloom_while_a_sprig_is_open_goes_there(tmp_path, monkeypatch):
    col, w = _window(tmp_path, monkeypatch)
    try:
        w._set_mode("build")
        w.selected_scene_id = "a"
        w._refresh_all()
        w._add_item(SourceConfig(id="title", kind="text", name="Title", settings={"text": "hi"}))
        other = next(s.id for s in col.scenes if s.kind == "show" and s.id != "a")
        assert w.in_place is not None
        w._pick_bloom(other)
        assert w.in_place is None and w.selected_scene_id == other
        _turn()
        assert w.selected_scene_id == other
    finally:
        w.close()
