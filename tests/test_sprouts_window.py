"""Tools › Sprouts (0.8): the window on sprigcast/sprouts.py. Petal's mockups: petal/settings-07 sprouts-*."""

import pytest
from PySide6.QtWidgets import QApplication

from sprigcast import sprouts
from sprigcast.app import sprouts_window as sw
from sprigcast.core.scene import Canvas, Scene, SceneCollection, SourceConfig


@pytest.fixture(autouse=True)
def own_file(monkeypatch, tmp_path):
    monkeypatch.setattr(sprouts, "_path", lambda name=sprouts.FILE: tmp_path / name)
    sprouts._DATA.clear()
    monkeypatch.setattr(sprouts, "_changed", lambda: None)  # nothing to listen to in a test
    monkeypatch.setattr(sprouts, "needs", lambda step: "Barrel Roll" if step["kind"] == "spin" else "")
    yield
    sprouts._DATA.clear()


def _collection():
    return SceneCollection(
        canvases=[Canvas(id="horizontal", width=1920, height=1080)],
        sources=[SourceConfig(id="mic", kind="audio_input", name="Mic"),
                 SourceConfig(id="cam", kind="camera", name="Camera"),
                 SourceConfig(id="fb", kind="media", name="flashbang.mp3")],
        scenes=[Scene(id="b1", name="Gaming", canvas="horizontal"),
                Scene(id="soon", name="Starting Soon", canvas="horizontal")])


def _window(qtbot=None):
    app = QApplication.instance() or QApplication([])
    w = sw.SproutsWindow(None, _collection())
    w.resize(1180, 760)
    w.show()
    app.processEvents()
    return w


def test_no_sprouts_says_how_to_start():
    w = _window()
    assert w.empty.isVisible() and not w.head.isVisible()
    assert "+ New" in w.empty_words.text() and "Ready-Made" in w.empty_words.text()
    w.close()


def test_new_makes_and_saves_one_and_asks_for_a_when():
    w = _window()
    w.make_new()
    assert [s["name"] for s in sprouts.all_sprouts()] == ["New Sprout"]
    assert w.head.isVisible() and "Add a When" in w.note.text()
    w._new_when("live")  # nothing to fill in: added at once
    saved = sprouts.all_sprouts()[0]
    assert [x["kind"] for x in saved["when"]] == ["live"]
    assert not w.pace.isVisible(), "Each Viewer Waits and One At a Time mean nothing for Stream Whens (Fir)"
    w.close()


def test_a_step_from_its_pop_up_is_saved_with_a_true_summary(monkeypatch):
    w = _window()
    w.make_new()
    monkeypatch.setattr(w, "_edit", lambda row, step, new=False: {**row, "on_kind": "source", "on": "cam",
                                                                   "for_s": 3})
    w._new_step("brightness")
    step = sprouts.all_sprouts()[0]["do"][0]
    assert (step["on"], step["for_s"], step["soft"]) == ("cam", 3, True)
    assert w._rows[0]._said == "Camera · 3 sec · Softer Flashes"
    w.close()


def test_a_step_that_needs_a_plugin_says_so_and_offers_it():
    w = _window()
    w.make_new()
    w.current["do"].append(sprouts.clean_step({"kind": "spin", "on_kind": "source", "on": "cam"}))
    w.commit()
    w.fill_sprout()
    assert w._rows[0]._said == "Needs Barrel Roll"
    w.close()


def test_a_taken_command_word_is_said_and_not_saved():
    sprouts.save(sprouts.clean({"name": "One", "when": [{"kind": "command", "word": "flash"}]}))
    w = _window()
    w.make_new()
    w.current["when"].append(sprouts.clean_when({"kind": "command", "word": "flash"}))
    assert not w.commit()
    assert "!flash" in w.note.text()
    assert [s["when"] for s in sprouts.all_sprouts() if s["name"] == "New Sprout"] == [[]]
    w.close()


def test_ready_made_starts_a_new_one_with_the_mic_picked():
    w = _window()
    w.make_new(sw.READY[2])  # Mute Mic 10 s
    made = sprouts.all_sprouts()[0]
    assert made["name"] == "Mute Mic 10 s" and made["do"][0]["sound"] == "mic" and made["do"][0]["for_s"] == 10
    w.close()


def test_summaries_say_time_and_places_plainly():
    garden = sw.Garden(_collection())
    assert sw.summary(sprouts.clean_step({"kind": "wait", "seconds": 300}), garden)[0] == "5 min"
    assert sw.summary(sprouts.clean_step({"kind": "bloom", "bloom": "soon"}), garden)[0] == "Starting Soon · Stays"
    said, missing = sw.summary(sprouts.clean_step({"kind": "sound"}), garden)
    assert missing and said == "Pick a Sound"
    assert sw.summary(sprouts.clean_when({"kind": "live"}), garden, step=False)[0] == "All Places"
    assert sw.summary(sprouts.clean_when({"kind": "command", "word": "hi", "cost": 2500}), garden,
                      step=False)[0] == "!hi · All Places · Everyone · 2,500 Points"  # (Petal) labels have the comma


def test_stop_shows_only_while_it_runs(monkeypatch):
    w = _window()
    w.make_new()
    assert not w.stop_button.isVisible()
    monkeypatch.setattr(sprouts, "state", lambda: {"running": [{"sprout": w.current["id"]}], "waiting": []})
    w._look(force=True)
    assert w.stop_button.isVisible()
    w.close()


def test_a_narrow_window_folds_the_list_to_icons():
    w = _window()
    w.make_new()
    w.resize(900, 700)
    QApplication.processEvents()
    button = w.pick_buttons[w.current["id"]]
    assert button.text() == "" and button.toolTip() == "New Sprout"
    w.close()


def test_the_add_step_list_hides_lights_until_a_light_is_added(monkeypatch):
    from sprigcast import light_steps

    monkeypatch.setattr(light_steps, "available", lambda: False)
    picker = sw.Picker("Add Step", sprouts.STEPS, sw.STEP_ICONS, hide=("lights",))
    assert "lights" not in picker.buttons and "brightness" in picker.buttons
    assert set(picker.buttons) == set(sprouts.STEPS) - {"lights"}


def test_folded_the_waiting_line_is_a_tile_with_its_count(monkeypatch):
    w = _window()
    w.make_new()
    monkeypatch.setattr(sprouts, "state", lambda: {"running": [], "waiting": [
        {"id": "a", "sprout": w.current["id"], "name": "New Sprout", "user": "CozyFern", "platform": "twitch"}]})
    w.resize(900, 700)
    QApplication.processEvents()
    w._look(force=True)
    assert w.wait_tile is not None and w.wait_tile.isVisible() and w.wait_tile.text() == "1"
    assert not any(row.isVisible() for row in w.wait_rows)
    w.close()
