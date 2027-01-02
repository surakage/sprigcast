"""Tools › Sprouts: the page on sprigcast/sprouts.py (Petal's drawings: petal/pc-08 sprouts-*)."""

import json
import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox

from sprigcast import sprout_history, sprout_values, sprouts
from sprigcast.app import sprout_boxes as boxes
from sprigcast.app import sprout_picker as sp
from sprigcast.app import sprout_words as words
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


def _pump(times=3):
    for _ in range(times):
        QApplication.processEvents()


def _window(*steps, whens=(), size=(1160, 800), **more):
    """The page, with one Sprout open when there are steps, triggers or anything else to give it."""
    app = QApplication.instance() or QApplication([])
    if steps or whens or more:
        sprouts.save(sprouts.clean({"name": "Flash", "when": list(whens), "do": list(steps), **more}))
    w = sw.SproutsWindow(None, _collection())
    w.resize(*size)
    w.show()
    app.processEvents()
    return w


def _row(w, kind):
    return next(r for r in w.page.rows if r.step["kind"] == kind)


def _drag(w, kind, to, y):
    """Carry a step by its grip to y down a widget."""
    grip = _row(w, kind).grip
    start = QPoint(4, 8)
    end = grip.mapFromGlobal(to.mapToGlobal(QPoint(60, y)))
    QTest.mousePress(grip, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(grip, start + QPoint(0, 20))
    QTest.mouseMove(grip, end)
    QTest.mouseRelease(grip, Qt.MouseButton.LeftButton, pos=end)
    _pump()


def test_no_sprouts_offers_a_new_one():
    w = _window()
    assert w.empty.isVisible() and not w.right.isVisible()
    w.close()


def test_a_new_one_is_saved_with_the_trigger_and_step_picked(monkeypatch):
    from sprigcast.app import sprout_rows

    w = _window()
    w.make_new()
    assert [s["name"] for s in sprouts.all_sprouts()] == ["New Sprout"]
    monkeypatch.setattr(sprout_rows, "pick_when", lambda ctx, parent: {"kind": "command", "word": "flash"})
    w.page.add_when()
    monkeypatch.setattr(sprout_rows, "pick_step", lambda ctx, parent, inside: {"kind": "brightness"})
    w.page.add_step(w.current["do"], ())
    w.flush()
    saved = sprouts.all_sprouts()[0]
    assert saved["when"][0]["word"] == "flash" and saved["do"][0]["kind"] == "brightness"
    assert w.page.opened is w.current["do"][0], "what's added opens, ready to set"
    w.close()


def test_every_trigger_and_step_draws_and_opens():
    w = _window({"kind": "wait"})
    for kind in sprouts.WHENS:
        when = sprouts.clean_when({"kind": kind})
        w.current["when"] = [when]
        w.page.show_sprout(w.current, when)
        _pump(1)
        assert w.page.whens[0][1].full, kind
    w.current["when"] = []
    for kind in sprouts.STEPS:
        w.current["do"] = []
        step = w.page.insert_step(w.current["do"], {"kind": kind})
        assert step is not None, kind
        w.page.show_sprout(w.current, step)
        _pump(1)
        assert _row(w, kind).name.full, kind
    w.current["do"] = []
    w.close()


def test_every_picker_tile_makes_its_trigger_or_step():
    w = _window({"kind": "wait"})
    for tiles, clean in ((sp.when_tiles(w.page), sprouts.clean_when), (sp.step_tiles(w.page, ()), sprouts.clean_step)):
        shown = [t for group in tiles.values() for t in group]
        assert len(shown) > 20
        for tile in shown:
            assert clean(dict(tile.row)) is not None, tile
    w.close()


def test_a_step_is_dragged_into_a_block_and_out_again():
    w = _window({"kind": "shake"}, {"kind": "if", "do": [{"kind": "flip"}], "else": [{"kind": "blur"}]},
                {"kind": "wait"})
    flip = _row(w, "flip")
    _drag(w, "shake", flip, flip.height() - 2)
    assert [s["kind"] for s in w.current["do"]] == ["if", "wait"]
    assert [s["kind"] for s in w.current["do"][0]["do"]] == ["flip", "shake"]
    wait = _row(w, "wait")
    _drag(w, "flip", wait, wait.height() - 2)
    assert [s["kind"] for s in w.current["do"]] == ["if", "wait", "flip"]
    w.flush()
    assert [s["kind"] for s in sprouts.all_sprouts()[0]["do"]] == ["if", "wait", "flip"]
    w.close()


def test_a_block_never_lands_in_itself_or_too_deep():
    deep = {"kind": "wait"}
    for _ in range(sprouts.DEEPEST):
        deep = {"kind": "repeat", "do": [deep]}
    w = _window({"kind": "together", "do": [{"kind": "shake"}]}, deep)
    outer = w.current["do"][0]
    homes = {id(h.steps): h for h in w.page.lists}
    assert not w.page._may_land(homes[id(outer["do"])], outer)
    inner = w.current["do"][1]
    while inner["do"][0]["kind"] == "repeat":
        inner = inner["do"][0]
    assert not w.page._may_land(homes[id(inner["do"])], outer)
    w.close()


def test_a_step_is_copied_deleted_and_switched_off():
    w = _window({"kind": "shake"}, {"kind": "wait"})
    w.page.copy_step(_row(w, "shake"))
    _pump()
    assert [s["kind"] for s in w.current["do"]] == ["shake", "shake", "wait"]
    w.page.delete_step(_row(w, "shake"))
    _pump()
    _row(w, "wait").switch.setChecked(False)
    w.flush()
    saved = sprouts.all_sprouts()[0]["do"]
    assert [(s["kind"], s.get("off", False)) for s in saved] == [("shake", False), ("wait", True)]
    w.close()


def test_a_taken_command_word_is_said_and_the_rest_is_saved():
    sprouts.save(sprouts.clean({"name": "One", "when": [{"kind": "command", "word": "flash"}]}))
    w = _window()
    w.make_new()
    w.current["when"].append(sprouts.clean_when({"kind": "command", "word": "flash"}))
    w.name_box.setText("Two")
    w.page.changed()
    w.page.draw()
    assert "flash" in w.page.whens[0][2].full
    w._renamed()
    assert not w.commit()
    assert {s["name"]: len(s["when"]) for s in sprouts.all_sprouts()} == {"One": 1, "Two": 0}
    w.close()


def test_a_copy_leaves_the_command_word_and_keeps_its_steps():
    w = _window({"kind": "shake"}, whens=[{"kind": "command", "word": "flash"}])
    w.copy_sprout()
    assert [s["name"] for s in sprouts.all_sprouts()] == ["Flash", "Flash Copy"]
    assert sprouts.all_sprouts()[1]["do"][0]["kind"] == "shake"
    w.close()


def test_every_ready_made_one_is_made_whole():
    w = _window()
    for ready in words.READY:
        w.make_new(ready)
        assert w.current["name"] == ready[0]
        assert len(w.current["do"]) == len(ready[3]), ready[0]
    assert len(sprouts.all_sprouts()) == len(words.READY)
    mic = [s for sprout in sprouts.all_sprouts() for s in sprouts.every_step(sprout["do"]) if s["kind"] == "mute"]
    assert all(s["sound"] == "mic" for s in mic)
    w.close()


def test_summaries_say_time_and_places_plainly():
    garden = words.Garden(_collection())
    assert words.summary(sprouts.clean_step({"kind": "wait", "seconds": 300}), garden)[0] == "5 min"
    said, missing = words.summary(sprouts.clean_step({"kind": "mute"}), garden)
    assert missing and "Sound" in said
    assert "2,500 Points" in words.summary(sprouts.clean_when({"kind": "command", "word": "hi", "cost": 2500}), garden, step=False)[0]


def test_a_command_added_after_a_big_step_starts_as_mods(monkeypatch):
    from sprigcast.app import sprout_rows

    w = _window({"kind": "bloom", "bloom": "b1"})
    monkeypatch.setattr(sprout_rows, "pick_when", lambda ctx, parent: {"kind": "command", "word": "brb"})
    w.page.add_when()
    w.flush()
    assert sprouts.all_sprouts()[0]["when"][0]["who"] == "moderators"
    w.close()


def test_kick_lists_kicks_own_rewards(monkeypatch):
    from sprigcast import sprout_rewards

    monkeypatch.setattr(sprout_rewards, "picker", lambda place: [
        {"id": place[0], "title": f"On {place}", "cost": 5, "usable": True, "why": "", "tag": ""}])
    w = _window(whens=[{"kind": "reward", "reward": "t"}])
    w.page.toggle(w.current["when"][0])
    _pump()
    place = next(b for b in w.page.findChildren(QComboBox) if b.findData("kick") >= 0)
    place.setCurrentIndex(place.findData("kick"))
    place.activated.emit(place.currentIndex())
    _pump()
    assert (w.current["when"][0]["platform"], w.current["when"][0]["reward"]) == ("kick", ""), "Twitch's reward was kept for Kick"
    w.close()


def test_a_removed_sprig_is_asked_for_and_never_swapped():
    w = _window({"kind": "blur", "on": "gone"})
    step = w.current["do"][0]
    w.page.toggle(step)
    _pump()
    assert step["on"] == "gone", "nothing is picked in its place"
    assert words.summary(step, w.garden)[1], "and it's asked for"
    w.close()


def test_test_marks_each_step_and_leaves_chat_out():
    w = _window({"kind": "wait", "seconds": 0.1}, {"kind": "say", "words": "Hi"},
                {"kind": "mute"})
    w.test_button.click()
    for _ in range(300):
        _pump(1)
        if not sprouts.RUNNING:
            break
        time.sleep(0.01)
    w._look(force=True)
    assert w.page.marks["0"]["went"] == "done"
    assert w.page.marks["1"]["went"] == "left"
    assert w.page.marks["2"]["went"] == "bad" and "ound" in _row(w, "mute").said.full
    w.close()


def test_stop_shows_only_while_it_runs(monkeypatch):
    w = _window({"kind": "wait"})
    assert not w.stop_button.isVisible()
    monkeypatch.setattr(sprouts, "state", lambda: {"running": [{"sprout": w.current["id"], "trying": False}], "waiting": []})
    w._look(force=True)
    assert w.stop_button.isVisible() and not w.test_button.isVisible()
    w.close()


def test_the_waiting_line_is_shown(monkeypatch):
    w = _window({"kind": "wait"})
    monkeypatch.setattr(sprouts, "state", lambda: {"running": [], "waiting": [
        {"id": "a", "sprout": w.current["id"], "name": "Flash", "user": "CozyFern", "platform": "twitch"}]})
    w._look(force=True)
    assert w.wait_row.isVisible() and "1" in w.wait_words.full
    w.close()


def test_lights_are_only_offered_with_a_light(monkeypatch):
    from sprigcast import light_steps

    w = _window({"kind": "wait"})
    for there in (False, True):
        monkeypatch.setattr(light_steps, "available", lambda there=there: there)
        kinds = {t.row.get("kind") for group in sp.step_tiles(w.page, ()).values() for t in group}
        dim = [t for group in sp.step_tiles(w.page, ()).values() for t in group if t.row.get("kind") == "lights" and not t.why]
        assert bool(dim) is there, kinds
    w.close()


def test_words_with_chips_come_back_as_they_were():
    w = _window({"kind": "say", "words": "Hi {user}, {value:hugs given} hugs"})
    box = boxes.WordsBox("Hi {user}, {value:hugs given} hugs")
    assert box.words() == "Hi {user}, {value:hugs given} hugs"
    w.close()


def test_a_value_is_renamed_in_every_sprout():
    sprout_values.make("hits", "whole", "0")
    w = _window({"kind": "value", "name": "hits", "how": "add", "value": "1"}, {"kind": "say", "words": "{value:hits} hits"})
    assert sprouts.users_of("hits") == ["Flash"]
    w.open_page("values")
    w.values_page._rename("hits", "Big Hits")
    _pump()
    w.open_page("sprouts")
    first, second = w.current["do"]
    assert first["name"] == "big hits" and second["words"] == "{value:big hits} hits"
    assert [r["name"] for r in sprout_values.rows()] == ["big hits"]
    w.close()


def test_history_says_how_it_went_and_filters():
    w = _window({"kind": "wait"})
    for went, why in (("worked", ""), ("bad", "the file was moved")):
        sprout_history.add({"at": time.time(), "sprout": w.current["id"], "name": "Flash", "kind": "live", "went": went, "why": why,
                            "step": "picture", "who": {}})
    w.open_page("history")
    assert w.history_page.table.box.count() == 2
    w.history_page._bad_only(True)
    _pump()
    assert w.history_page.table.box.count() == 1
    w.close()


def test_a_shared_one_has_no_links_or_folders_in_it():
    made = sprouts.clean({"name": "A", "folder": "Mine", "do": [
        {"kind": "link", "url": "https://discord.com/api/webhooks/1/secret"},
        {"kind": "together", "do": [{"kind": "sound", "file": "C:/Users/Someone/bang.mp3"}]}]})
    text = json.dumps(sw.shared(made))
    assert "secret" not in text and "Someone" not in text and "Mine" not in text
    assert sprouts.clean(sw.shared(made)["sprout"])["name"] == "A"


@pytest.mark.parametrize("size", [(1024, 640), (1160, 800), (1500, 950)])
def test_nothing_is_wider_than_the_page(size):
    long = "A Very Long Name That Goes On And On For A Viewer Reward"
    w = _window({"kind": "say", "words": long * 3}, {"kind": "if", "do": [{"kind": "glide"}], "else": [{"kind": "say", "words": long}]},
                whens=[{"kind": "command", "word": "flash"}], size=size, only=[{"test": "live", "op": "is", "left": "", "right": ""}])
    for step in list(sprouts.every_step(w.current["do"])):
        w.page.opened = step
        w.page.draw()
        _pump(1)
        assert w.page.scroller.widget().width() <= w.page.scroller.viewport().width(), step["kind"]
    w.close()


def test_every_icon_is_really_drawn():
    from sprigcast.app import sprout_look as look

    QApplication.instance() or QApplication([])
    named = {*words.WHEN_ICONS.values(), *words.STEP_ICONS.values(), *words.API_ICONS.values(), *words.GROUP_ICONS.values(), *words.SPROUT_ICONS}
    for name in sorted(named):
        image = look.icon(name, 24).pixmap(24, 24).toImage()
        inked = sum(image.pixelColor(x, y).alpha() > 60 for x in range(image.width()) for y in range(image.height()))
        assert inked > image.width() * image.height() * 0.06, f"{name} is hardly there"


def test_the_other_way_is_a_choice_of_show_and_mute():
    w = _window({"kind": "leaf", "item": "cam"}, {"kind": "mute", "sound": "mic"})
    for step, name in zip(w.current["do"], ("show", "muted"), strict=True):
        w.page.toggle(step)
        _pump()
        box = next(b for b in w.page.findChildren(QComboBox) if b.findData("flip") >= 0)
        box.activated.emit(box.findData("flip"))
        assert step["flip"] and "The Other Way" in words.summary(step, w.garden)[0]
        box.activated.emit(box.findData("no"))
        assert not step["flip"] and not step[name]
    w.close()


def test_every_list_fits_its_longest_choice_and_boxes_sit_by_their_names():
    """(user 12-29) "too much empty space and make sure the input boxes are as big as the biggest option"."""
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox

    w = _window({"kind": "wait"}, size=(1280, 800))
    for kind in sprouts.STEPS:
        w.current["do"] = []
        step = w.page.insert_step(w.current["do"], {"kind": kind})
        w.page.show_sprout(w.current, step)
        _pump(2)
        for box in w.page.findChildren(QComboBox):
            option = QStyleOptionComboBox()
            box.initStyleOption(option)
            room = box.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, box).width() - 4
            longest = max(box.fontMetrics().horizontalAdvance(box.itemText(n)) for n in range(box.count()))
            assert longest <= room or box.width() == boxes.PICK_MOST, f"{kind}: {box.accessibleName()} is cut"
            assert longest + 40 >= room or box.width() == boxes.PICK_LEAST, f"{kind}: {box.accessibleName()} is mostly empty"
    w.current["do"] = []
    w.close()


def test_the_cards_never_grow_wider_than_the_page():
    from PySide6.QtWidgets import QScrollArea

    w = _window({"kind": "wait"}, size=(1280, 800))
    for width in (1280, 1160, 1024):
        w.resize(width, 700)
        for kind in sprouts.STEPS:
            w.current["do"] = []
            both = w.page.insert_step(w.current["do"], {"kind": "together"})
            w.page.show_sprout(w.current, w.page.insert_step(both["do"], {"kind": kind}))
            _pump(3)
            for area in w.page.findChildren(QScrollArea):
                if area.isVisible() and area.widget():
                    assert area.widget().width() <= area.viewport().width(), f"{kind} at {width}"
    w.current["do"] = []
    w.close()


def test_the_alert_step_lists_my_alerts_and_the_alerts_page_sees_it():
    from sprigcast.app import alerts_page
    from sprigcast.core import alert_versions

    w = _window({"kind": "if", "do": [{"kind": "alert", "alert": "Hype Time"}]})
    mine = [{"id": "a1", "name": "Hype Time", "on": True}, {"id": "a2", "name": "New High Score", "on": True}]
    w.garden.alerts = words.Garden(SceneCollection(canvases=[], scenes=[], sources=[
        SourceConfig(id="al", kind="alerts", name="Alerts", settings={alert_versions.MINE: mine})])).alerts
    assert w.garden.alerts == ["Hype Time", "New High Score"]
    step = w.current["do"][0]["do"][0]
    w.page.show_sprout(w.current, step)
    _pump()
    box = next(b for b in w.page.findChildren(QComboBox) if b.accessibleName() == "Alert")
    assert box.currentText() == "Hype Time"
    box.setCurrentIndex(1)
    box.activated.emit(1)
    assert step["alert"] == "New High Score"
    assert alerts_page._in_sprouts() & {"hype time", "new high score"}
    w.close()


def test_a_sprout_on_with_nothing_in_it_says_so(monkeypatch):
    """(Dew, build 18, F6; Petal) on, with no When or no Do: "Does nothing yet. Add a When and a Do." in amber."""
    from sprigcast.app import sprout_rows

    w = _window()
    w.make_new()
    _pump()
    w.on_switch.setChecked(True)
    _pump()
    assert w.current["on"] and not w.idle_note.isHidden()
    assert w.idle_note.text() == "Does nothing yet. Add a When and a Do."
    monkeypatch.setattr(sprout_rows, "pick_when", lambda ctx, parent: {"kind": "command", "word": "flash"})
    w.page.add_when()
    w.flush()
    assert w.idle_note.text() == "Does nothing yet. Add a Do.", "only what's missing"
    monkeypatch.setattr(sprout_rows, "pick_step", lambda ctx, parent, inside: {"kind": "brightness"})
    w.page.add_step(w.current["do"], ())
    w.flush()
    assert w.idle_note.isHidden()
    w.close()
