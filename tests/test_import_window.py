"""Gardens › Import › Import Window… (0.7, Petal's imp-pick / imp-done): From, Pick One, What Comes Over, then
Brought In and Needs a Look, all counted from the real files and the garden made."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _obs(path, scenes=2, sounds=1):
    sources = [{"id": "scene", "name": f"Scene {i}", "settings": {"items": []}} for i in range(scenes)]
    sources += [{"id": "wasapi_input_capture", "name": f"Mic {i}", "settings": {}} for i in range(sounds)]
    sources += [{"id": "color_source", "name": "Wall", "settings": {}}]
    path.write_text(json.dumps({"name": path.stem, "sources": sources, "scene_order": [], "current_scene": "Scene 0"}))


def test_counts_come_from_the_file(tmp_path):
    from sprigcast.app.import_window import counts, when_words

    _obs(tmp_path / "Streaming.json", scenes=3, sounds=2)
    info = counts(tmp_path / "Streaming.json")
    assert (info["app"], info["scenes"], info["sources"], info["sounds"]) == ("obs", 3, 3, 2)
    assert counts(tmp_path / "missing.json") is None
    assert when_words(60) == "Changed Today" and when_words(400 * 86400) == "Changed Over a Year Ago"


def test_the_window_picks_imports_and_says_what_came_in(tmp_path, monkeypatch):
    from test_add_menu import _window

    from sprigcast.app.import_window import ImportWindow

    col, w = _window(tmp_path, monkeypatch)
    try:
        scenes = tmp_path / "obs-studio" / "basic" / "scenes"
        scenes.mkdir(parents=True)
        _obs(scenes / "Streaming.json", scenes=2, sounds=1)
        _obs(scenes / "Podcast.json", scenes=4, sounds=0)
        monkeypatch.setenv("APPDATA", str(tmp_path))
        win = ImportWindow(w)
        assert win.apps["obs"].isChecked() and "2 Found" in win.apps["obs"].line.text()
        assert "None Found" in win.apps["streamlabs"].line.text()
        names = [r.name.text() for r in win.rows.values()]
        assert names == ["Podcast", "Streaming"] and win.picked.stem == "Podcast"
        over = [win.over_rows.itemAt(i).widget() for i in range(win.over_rows.count())]
        assert len(over) == 2  # 4 scenes, 1 source; no sounds, no OBS profile: nothing more is promised
        win.rows[scenes / "Streaming.json"].click()
        assert win.picked.stem == "Streaming" and win.over_rows.count() == 3  # its 1 sound too
        win.go.click()
        assert win.pages.currentWidget() is not None and win.pages.count() == 1 and win.done_button.isVisibleTo(win) and win.go.isHidden()
        assert win.ready.text() == "Streaming Is Ready" and "OBS Studio" in win.ready_from.text()
        assert win.open_now.isVisibleTo(win) and not win.open_it.isVisibleTo(win)  # it's open already
        assert win.brought.count() >= 2
        win.reject()
    finally:
        w.close()
