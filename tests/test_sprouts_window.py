"""Tools › Sprouts (0.8): the window on sprigcast/sprouts.py. Petal's mockups: petal/settings-07 sprouts-*."""

import time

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
    shown = {k: row for k, row in sprouts.STEPS.items() if k not in sprouts.NOT_IN_WINDOW}
    picker = sw.Picker("Add Step", shown, sw.STEP_ICONS, hide=("lights",))
    assert "lights" not in picker.buttons and "brightness" in picker.buttons
    assert set(picker.buttons) == set(shown) - {"lights"}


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


# (user 2026-12-29, "the flow does not work, and its buggy")

def test_kick_lists_kicks_own_rewards(monkeypatch):
    from sprigcast import sprout_rewards

    monkeypatch.setattr(sprout_rewards, "picker", lambda place: [
        {"id": place[0], "title": f"On {place}", "cost": 5, "usable": True, "why": "", "tag": ""}])
    w = _window()
    card = sw.EditCard(sprouts.clean_when({"kind": "reward", "reward": "t"}), w.garden, step=False, parent=w)
    assert card.values()["reward"] == "t"
    place = next(b for b in card.findChildren(sw.QComboBox) if b.findData("kick") >= 0)
    place.setCurrentIndex(place.findData("kick"))
    assert card.values()["reward"] == "", "Twitch's reward was kept for Kick"
    card._rewards.setCurrentIndex(card._rewards.findData("k"))
    assert (card.values()["platform"], card.values()["reward"]) == ("kick", "k")
    w.close()


def test_a_removed_sprig_is_asked_for_and_never_swapped():
    w = _window()
    collection = _collection()
    collection.sources.append(SourceConfig(id="game", kind="game_capture", name="Game"))
    garden = sw.Garden(collection)
    gone = sprouts.clean_step({"kind": "blur", "on": "gone"})
    assert sw.EditCard(gone, garden, step=True, parent=w).values()["on"] == ""
    kept = sprouts.clean_step({"kind": "blur", "on": "game"})
    assert sw.EditCard(kept, garden, step=True, parent=w).values()["on"] == "game"
    text = sprouts.clean_step({"kind": "text"})
    assert sw.EditCard(text, garden, step=True, parent=w).values()["item"] == "", "a camera isn't a text"
    w.close()


def test_a_when_with_a_problem_stays_open_and_says_it():
    w = _window()
    w.make_new()
    card = sw.EditCard(sprouts.clean_when({"kind": "command"}), w.garden, step=False, new=True, parent=w)
    card.check = lambda when: sprouts.why_not({**w.current, "when": [when]})
    card.accept()
    assert card.result() == 0 and card.wrong.text() == "Give the command a word."
    w.close()


def test_a_copy_without_its_word_keeps_its_other_changes():
    sprouts.save(sprouts.clean({"name": "One", "when": [{"kind": "command", "word": "flash"}]}))
    w = _window()
    w._copy()
    w.name_box.setText("Two")
    w._renamed()
    assert [s["name"] for s in sprouts.all_sprouts()] == ["One", "Two"]
    assert "word" in w.note.text()
    w.close()


def test_a_command_added_after_a_big_step_starts_as_mods(monkeypatch):
    w = _window()
    w.make_new()
    w.current["do"].append(sprouts.clean_step({"kind": "bloom", "bloom": "b1"}))
    monkeypatch.setattr(w, "_edit", lambda row, step, new=False: {**row, "word": "brb"})
    w._new_when("command")
    assert sprouts.all_sprouts()[0]["when"][0]["who"] == "moderators"
    w.close()


def test_try_it_says_how_it_went():
    steps = [{"kind": "blur"}, {"kind": "say", "words": "Hi"}, {"kind": "mute"}]
    result = {"trying": True, "stopped": False, "step": -1, "problem": "", "skipped": []}
    sprout = sprouts.clean({"do": steps})
    assert sw.result_words(sprout, result) == ""
    assert "Step 3, Mute" in sw.result_words(sprout, {**result, "step": 2, "problem": "it has no sound picked"})
    assert "Say in Chat" in sw.result_words(sprout, {**result, "skipped": [1]})
    w = _window()
    w.make_new(sw.READY[3])  # Hydrate!: its only step is left out of Try It, and it said nothing at all
    w._try()
    for _ in range(200):
        QApplication.processEvents()
        if not sprouts.RUNNING:
            break
        time.sleep(0.01)
    w._look(force=True)
    assert "Say in Chat" in w.note.text()
    w.close()
