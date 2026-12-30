"""(Petal pc-08 ALERTS-SPEC, user "Looks good" 2026-12-29) Alerts' settings: cards, versions as tiles, four tabs."""
import wave
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

BITS = {"id": "v1", "for": "twitch:cheer", "rule": "at_least", "value": 1000, "set": {"text": "Big {bits}!"}}
HYPE = {"id": "m1", "name": "Hype Time", "on": True, "command": "hype", "who": "everyone", "wait": 30, "set": {}}


def make(settings=None, hotkeys=None):
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.store.alerts import AlertsSource as cls

    garden = SimpleNamespace(scenes=[], sources=[], hotkeys=dict(hotkeys or {}), bloom_key=lambda i: i)
    return SettingsDialog("Alerts", dict(cls.defaults), dict(settings or {}), None, cls=cls, collection=garden,
                          grab=SampleGrab(cls))


@pytest.fixture
def form(monkeypatch):
    app = QApplication.instance() or QApplication([])  # (held: one made here must outlive the pop-up)
    from sprigcast import community
    from sprigcast.chat import tikfinity

    monkeypatch.setattr(tikfinity, "SUPPORTED", True)  # (TikTok's step is Windows only: the page as it is there)
    monkeypatch.setattr(community, "reward_choices", lambda place="twitch": [("", "None"), ("r1", "Hydrate")])
    made = []

    def go(settings=None, hotkeys=None):
        made.append(make(settings, hotkeys))
        return made[-1]
    yield go
    for dialog in made:
        dialog.deleteLater()
    app.processEvents()


def sound(path, seconds):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(8000)
        f.writeframes(b"\0\0" * int(8000 * seconds))
    return str(path)


def names(step):
    return [tile.words.text() for tile in step.tiles]


def test_every_alert_is_a_card_and_nothing_is_lost(form):
    from sprigcast.store import alerts as al

    d = form({"raid_text": "{name} is here!", "follow_card_color": "#3b1d5ae6"})
    steps = d.alerts_page.steps
    assert list(d.step_cards) == ["Quick Start", "Twitch", "YouTube", "Kick", "TikTok", "My Alerts", "Pick a Look"]
    for place, kinds in al.PLACE_KINDS.items():
        assert list(steps[al.PLACE_NAMES[place]].cards) == list(kinds)
    values = d.values()
    assert set(al.AlertsSource.defaults) - {"show_badge"} <= set(values)
    assert values["raid_text"] == "{name} is here!" and values["follow_card_color"] == "#3b1d5ae6"
    assert len(dict.keys(d.fields)) < 20  # an alert's settings are values, not hundreds of boxes
    for step in steps.values():  # opened and looked through, every tab: still nothing to save
        for which in list(step.cards):
            step.open(which)
            for button in step.pill.group.buttons():
                button.click()
        step.back()
    assert d.to_save({"raid_text": "{name} is here!", "follow_card_color": "#3b1d5ae6"}) == {
        "raid_text": "{name} is here!", "follow_card_color": "#3b1d5ae6"}


def test_the_cards_switch_and_the_open_alerts_switch_are_one(form):
    d = form()
    twitch = d.alerts_page.steps["Twitch"]
    d.step_stack.setCurrentIndex(1)
    twitch.cards["raid"].switch.click()
    assert d.values()["raid_on"] is False
    twitch.open("raid")
    assert d.preview_focus == "twitch:raid" and not twitch.switch.isChecked()
    twitch.switch.click()
    assert d.values()["raid_on"] is True and twitch.cards["raid"].switch.isChecked()


def test_a_version_is_added_changed_and_saved(form):
    d = form({"cheer_text": "Thanks {name}"})
    d.show()
    d.step_lines[1][0].click()
    twitch = d.alerts_page.steps["Twitch"]
    QTest.mouseClick(twitch.cards["cheer"], Qt.MouseButton.LeftButton)
    assert names(twitch) == ["Every Cheer"] and d.alerts_page.delete.isHidden()
    assert twitch.rows["when"].isHidden() and not twitch.rows["fewest"].isHidden()
    QTest.mouseClick(twitch.add_tile, Qt.MouseButton.LeftButton)
    assert names(twitch) == ["Every Cheer", "100 or More"] and twitch.row["set"]["text"] == "Thanks {name}"
    assert not twitch.rows["when"].isHidden() and twitch.rows["fewest"].isHidden()
    assert not d.alerts_page.delete.isHidden()
    twitch.boxes["text"].setText("Wow {name}")
    twitch.amount.setValue(1000)
    assert names(twitch) == ["Every Cheer", "1,000 or More"]
    assert d.preview_focus == f"twitch:cheer:#{twitch.row['id']}"
    twitch.boxes["rule"].setCurrentIndex(twitch.boxes["rule"].findData("exactly"))
    d.alerts_page.duplicate.click()
    assert names(twitch) == ["Every Cheer", "Exactly 1,000", "Exactly 1,000 2"]
    d.alerts_page.delete.click()
    assert names(twitch) == ["Every Cheer", "Exactly 1,000"] and twitch.row is None
    saved = d.to_save({"cheer_text": "Thanks {name}"})
    assert set(saved) == {"cheer_text", "versions"} and saved["cheer_text"] == "Thanks {name}"
    assert [(r["rule"], r["value"], r["set"]["text"]) for r in saved["versions"]] == [("exactly", 1000, "Wow {name}")]


def test_exact_bits_become_versions_and_both_are_saved(form):
    before = {"bits2_amount": 69, "bits2_text": "Nice"}
    d = form(before)
    twitch = d.alerts_page.steps["Twitch"]
    assert twitch.cards["cheer"].note.text() == "2 versions"
    twitch.open("cheer")
    assert names(twitch) == ["Every Cheer", "Exactly 69"]
    saved = d.to_save(before)
    assert saved["bits2_amount"] == 0 and saved["versions"][0]["set"]["text"] == "Nice"


def test_only_rules_that_fit_are_offered(form):
    d = form({"versions": [{"id": "a", "for": "twitch:redeem", "rule": "reward", "value": "r1", "set": {}},
                           {"id": "b", "for": "twitch:follow", "rule": "random", "value": "", "set": {}}]})
    twitch, youtube = d.alerts_page.steps["Twitch"], d.alerts_page.steps["YouTube"]
    twitch.open("redeem")
    assert names(twitch) == ["Every Reward", "Hydrate"]
    twitch.open("follow")
    twitch.pick(twitch.page.versions("twitch", "follow")[0])
    assert twitch.rows["when"].isHidden()  # one kind only: nothing to pick
    twitch.add()
    assert names(twitch) == ["Every Follow", "Random", "Random 2"]
    youtube.open("resub")
    youtube.add()
    assert names(youtube) == ["Every Milestone", "6 Months or More"]
    assert youtube.boxes["rule"].findData("tier") < 0  # only Twitch has tiers


def test_a_sound_sets_how_long_the_alert_stays(form, tmp_path):
    d = form()
    twitch = d.alerts_page.steps["Twitch"]
    twitch.open("raid")
    stay = twitch.boxes["show_for"]
    twitch.boxes["sound"].setText(sound(tmp_path / "Big Horns.wav", 11.4))
    assert stay.value() == 12 and twitch.sound_pick.text() == "Big Horns.wav · 12 s"
    assert d.values()["raid_show_for"] == 12
    stay.lineEdit().setText("5")  # shorter goes back up, so the sound always finishes
    stay.interpretText()
    assert stay.value() == 12
    twitch.boxes["sound"].setText("")
    assert stay.value() == 6 and twitch.hear.isHidden()
    twitch.boxes["sound"].setText(sound(tmp_path / "ding.wav", 1))  # a short one never makes it shorter
    assert stay.value() == 6
    twitch.boxes["sound"].setText(sound(tmp_path / "Long.wav", 9))
    stay.setValue(20)
    assert d.values()["raid_show_for"] == 20


def test_the_tab_stays_when_the_version_changes_and_rows_show_when_they_apply(form):
    d = form({"versions": [{**BITS, "set": {"media": "", "layout": "over"}}]})
    twitch = d.alerts_page.steps["Twitch"]
    twitch.open("cheer")
    twitch.pill.group.buttons()[1].click()
    assert twitch.rows["layout"].isHidden() and twitch.rows["text_place"].isHidden()
    twitch.boxes["media"].setText("/nowhere/party.gif")
    assert not twitch.rows["layout"].isHidden() and not twitch.rows["text_place"].isHidden()
    twitch.boxes["layout"].setCurrentIndex(twitch.boxes["layout"].findData("manual"))
    assert not twitch.rows["picture_xy"].isHidden() and twitch.rows["text_place"].isHidden()
    twitch.pick(twitch.page.versions("twitch", "cheer")[0])
    assert twitch.tab == "picture" and twitch.rows["layout"].isHidden()  # the version has no picture
    twitch.boxes["scene"].setCurrentIndex(1)
    assert twitch.row["set"]["scene"] and d.values()["cheer_scene"] == ""


def test_small_message_same_or_own(form):
    d = form({"raid_text_edge_size": 40, "raid_media": "/tmp/any.png"})
    twitch = d.alerts_page.steps["Twitch"]
    twitch.open("raid")
    twitch.pill.group.buttons()[2].click()
    assert twitch.boxes["small"].value() == "same" and twitch.rows["sub_font"].isHidden()
    twitch.boxes["small"].group.buttons()[1].click()
    values = d.values()
    assert values["raid_sub_match"] is False and values["raid_sub_edge_size"] == 40  # as it looked a moment ago
    assert not twitch.rows["sub_font"].isHidden()
    twitch.boxes["small"].group.buttons()[0].click()
    assert d.values()["raid_sub_match"] is True and d.values()["raid_sub_edge_size"] == 100


def test_use_on_all_alerts_copies_the_look_only(form):
    d = form({"versions": [BITS], "my_alerts": [HYPE], "follow_text_fill_color": "#ff8800", "raid_text": "Hi"})
    twitch = d.alerts_page.steps["Twitch"]
    twitch.open("follow")
    twitch.pill.group.buttons()[2].click()
    twitch.use_on_all.click()
    values = d.values()
    assert values["kick_sub_text_fill_color"] == "#ff8800" and values["raid_text"] == "Hi"
    assert values["versions"][0]["set"]["text_fill_color"] == "#ff8800"
    assert values["versions"][0]["set"]["text"] == "Big {bits}!"
    assert values["my_alerts"][0]["set"]["text_fill_color"] == "#ff8800"


def test_my_alerts_are_made_named_and_deleted(form):
    d = form({"my_alerts": [HYPE]}, {"alerts:play:m1": "F9", "mic:toggle": "F8"})
    mine = d.alerts_page.steps["My Alerts"]
    assert mine.cards["m1"].note.text() == "!hype"
    mine.add_card.clicked.emit()
    assert mine.tab == "how" and mine.row["name"] == "My Alert"
    mine.boxes["name"].setText("Jump Scare")
    mine.boxes["command"].setText("!Scare")
    mine.boxes["hotkey"].setKeySequence("F8")
    assert "Jump Scare" in mine.back_link.text() and not mine.taken["hotkey"].isHidden()  # F8 is the mic's
    mine.boxes["hotkey"].setKeySequence("F10")
    assert mine.taken["hotkey"].isHidden() and mine.taken["command"].isHidden()
    new = mine.row["id"]
    mine.boxes["command"].setText("!hype")
    assert not mine.taken["command"].isHidden()
    mine.back()
    assert [c.words for c in mine.cards.values()] == ["Hype Time", "Jump Scare"]
    mine.delete_mine("m1")
    assert [r["name"] for r in d.values()["my_alerts"]] == ["Jump Scare"]
    assert d.alerts_page.key_changes() == {f"alerts:play:{new}": "F10", "alerts:play:m1": ""}


def test_test_plays_the_open_version_with_what_isnt_saved(form):
    d = form({"versions": [BITS]})
    twitch = d.alerts_page.steps["Twitch"]
    d.step_stack.setCurrentIndex(1)
    twitch.open("cheer")
    twitch.pick(twitch.page.versions("twitch", "cheer")[0])
    twitch.boxes["text"].setText("Not saved yet {bits}")
    d.test_button.click()
    assert d._grab.simulation == "twitch:cheer:#v1" and d._grab.film is not None
    assert d._grab._settings["versions"][0]["set"]["text"] == "Not saved yet {bits}"
    d._grab.simulate(None)


def test_leaving_a_step_closes_its_alert(form):
    d = form()
    twitch = d.alerts_page.steps["Twitch"]
    d.step_stack.setCurrentIndex(1)
    twitch.open("follow")
    d.step_lines[1][0].click()  # its own step goes back to the cards too
    assert twitch.opened is None
    twitch.open("follow")
    d.step_lines[2][0].click()
    assert twitch.opened is None and d.alerts_page.duplicate.isHidden() and d.preview_focus == "youtube:follow"


def test_a_saved_hotkey_reaches_the_app(form):
    from sprigcast.app.main_window import MainWindow

    d = form({"my_alerts": [HYPE]}, {"alerts:play:m1": "F9", "mic:toggle": "F8"})
    d.alerts_page.keys["m1"] = "F10"
    applied = []
    window = SimpleNamespace(collection=d.collection, _apply_hotkeys=lambda: applied.append(1))
    MainWindow._keep_alert_keys(window, d)
    assert d.collection.hotkeys == {"alerts:play:m1": "F10", "mic:toggle": "F8"} and applied
    MainWindow._keep_alert_keys(window, d)
    assert applied == [1]  # nothing new: the keys aren't set again


def test_a_card_has_only_the_rows_that_change_it(form):
    """(Petal) a row never does nothing: with no picture or scene the alert is the card."""
    step = form().alerts_page.steps["Twitch"]
    step.open("follow")
    step.pill.chip("text").click()
    on = {n for n, row in step.rows.items() if not row.isHidden() and n.startswith("text_")}
    assert {"text_style", "text_font", "text_size", "text_fill_color"} <= on and not {"text_edge", "text_shadow"} & on
    assert step.rows["small"].isHidden() and step.pill.chip("motion").isHidden()
    assert step.boxes["text_style"].itemText(0) == "Match the Look"
    step.pill.chip("picture").click()
    step.boxes["scene"].setCurrentIndex(1)  # a moving scene: big words over it
    assert not step.pill.chip("motion").isHidden() and step.rows["card_color"].isHidden()
    step.pill.chip("text").click()
    assert not step.rows["text_edge"].isHidden() and step.boxes["text_style"].itemText(0) == "Match the Scene"


def test_an_alerts_own_colors_show_and_go_back_to_the_look(form):
    d = form({"follow_own_look": True, "follow_card_color": "#112233", "follow_text_color": "#aabbcc"})
    step = d.alerts_page.steps["Twitch"]
    step.open("follow")
    step.pill.chip("picture").click()
    assert step.boxes["card_color"].text() == "#112233" and step.boxes["accent_color"].text() == ""  # (the old purple)
    step.boxes["card_color"].setText("")
    v = d.alerts_page.v
    assert v["follow_own_look"] is True  # its old text color is still its own
    step.pill.chip("text").click()
    assert step.boxes["text_fill_color"].text() == "#aabbcc"
    step.boxes["text_fill_color"].setText("")
    assert v["follow_text_color"] == "" and v["follow_card_color"] == ""
    step.pill.chip("picture").click()
    step.boxes["accent_color"].setText("#ff0000")
    assert v["follow_own_look"] is True and v["follow_accent_color"] == "#ff0000"
    step.boxes["accent_color"].setText("")
    assert v["follow_own_look"] is False


def test_the_cards_say_what_plays_an_own_alert(form):
    d = form({"my_alerts": [HYPE, {**HYPE, "id": "m9", "name": "Goal", "command": ""}]})
    cards = d.alerts_page.steps["My Alerts"].cards
    assert cards["m9"].note.text() == "Not Set" and cards["m9"].warned and not cards["m1"].warned


def test_an_own_alerts_name_has_the_cards_whole_width(form):
    d = form({"my_alerts": [{**HYPE, "name": "Subscriber Goal Reached"}]})
    d.step_stack.setCurrentIndex(d.step_stack.count() - 2)
    d.show()
    step = d.alerts_page.steps["My Alerts"]
    card = step.cards["m1"]
    QApplication.processEvents()
    assert card.note.y() > card.name.y() and card.note.x() == card.name.x()
    assert card.name.width() >= card.width() - 26 and step.add_card.height() == card.height()
    assert card.toolTip() == "Subscriber Goal Reached"
