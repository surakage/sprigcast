"""A plugin's own kinds of control in its settings pop-up (app/step_controls.py, Petal's plugins11 and plugins12)."""

import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QSlider

from sprigcast import plugins
from sprigcast.app import step_controls as sc

STORE = Path(__file__).resolve().parents[1] / "src" / "sprigcast" / "store"


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def pop_up(qapp, monkeypatch, store_imports_undone):
    from sprigcast.app.settings_dialog import SettingsDialog

    monkeypatch.setattr(plugins, "_IN_HELPER", True)
    made = []

    def make(stem, **settings):
        plugins.load_plugin_file(STORE / f"{stem}.py")
        module = sys.modules[f"sprigcast_plugin_{stem}"]
        cls = next(c for c in vars(module).values() if isinstance(c, type) and c.__module__ == module.__name__
                   and getattr(c, "steps", None))
        garden = SimpleNamespace(scenes=[], sources=[], bloom_key=lambda i: i)
        made.append(SettingsDialog(module.PLUGIN["name"], dict(cls.defaults), {**cls.defaults, **settings}, None,
                                   cls=cls, collection=garden))
        return made[-1]

    yield make
    for dialog in made:
        dialog.close()
        dialog.deleteLater()


@pytest.mark.parametrize("stem", ["next_stream", "ticker", "stream_timer", "text_to_speech", "live_count", "ad_break",
                                  "socials", "audio_visualizer"])
def test_nothing_touched_saves_what_was_there(pop_up, stem):
    dialog = pop_up(stem)
    values = dialog.values()
    for key, default in dialog.defaults.items():
        if key == "corners":  # (user 2026-12-09) an old "leaf" saves as Round
            continue
        assert values[key] == default, key


def test_days_and_times_are_one_list(pop_up):
    """(Petal 12-31) one row each, a bin on all but the last one, and "+ Add" gives the next day free."""
    dialog = pop_up("next_stream", when="Friday 7 PM", week="Wed, Sat 2 PM")
    rows = dialog.rows["when"]
    assert [pick.text() for _row, pick, _bin in rows.rows] == ["Friday 7 PM", "Wednesday 7 PM", "Sat 2 PM"]
    assert dialog.values()["week"] == "Wed, Sat 2 PM"  # as saved, until a row is changed
    rows.add.click()
    assert dialog.values()["week"] == "Wednesday 7 PM, Sat 2 PM, Sunday 2 PM"
    rows._remove(rows.rows[0][0])
    assert dialog.values()["when"] == "Wednesday 7 PM" and dialog.values()["week"] == "Sat 2 PM, Sunday 2 PM"
    for _ in range(2):
        rows._remove(rows.rows[0][0])
    assert dialog.values()["when"] == "Sunday 2 PM" and dialog.values()["week"] == "" and rows.rows[0][2].isHidden()
    module = sys.modules["sprigcast_plugin_next_stream"]
    now = datetime(2026, 12, 27, 12, 0)  # a Sunday
    assert module.all_times({"when": "Friday 7 PM", "week": "Wed, Sat 2 PM"}, now) == [
        datetime(2026, 12, 30, 19, 0), datetime(2027, 1, 1, 19, 0), datetime(2027, 1, 2, 14, 0)]


def test_a_share_of_one_is_a_percent(pop_up):
    dialog = pop_up("audio_visualizer", smoothing=0.6)
    box = dialog.fields["smoothing"]
    assert box.text() == "60" and dialog.values()["smoothing"] == 0.6
    box.lineEdit().setText("33")
    box.interpretText()
    assert dialog.values()["smoothing"] == 0.33


def test_a_day_and_its_time(qapp):
    when = sc.DayTime("fri 7 PM")
    assert when.day.currentText() == "Friday" and when.time.text() == "7 PM" and when.text() == "fri 7 PM"
    when.time.setText("8:30 PM")
    assert when.text() == "Friday 8:30 PM"
    when.setText("tonight 9 PM")  # words the day list doesn't have stay in the box
    assert when.day.currentIndex() == 0 and when.text() == "tonight 9 PM"


def test_messages_are_rows(pop_up):
    rows = pop_up("ticker", messages="One\nTwo").fields["messages"]
    assert [edit.text() for _row, edit in rows.rows] == ["One", "Two"]
    rows.add.click()
    assert rows.text() == "One\nTwo"  # an empty one isn't saved
    rows.rows[2][1].setText("Three")
    rows._remove(rows.rows[0][0])
    assert rows.text() == "Two\nThree"
    rows._remove(rows.rows[0][0])
    rows._remove(rows.rows[0][0])
    assert rows.text() == "" and len(rows.rows) == 1  # always a box to type in


def test_chat_and_a_reward_can_both_be_read(pop_up):
    dialog = pop_up("text_to_speech", chat_on=True, reward_on=False)
    assert dialog.fields["chat_on"].isChecked() and not dialog.fields["reward_on"].isChecked()
    dialog.fields["reward_on"].setChecked(True)
    assert dialog.values()["chat_on"] is True and dialog.values()["reward_on"] is True


def test_a_row_of_pills_goes_by_its_own_name(pop_up, monkeypatch):
    """(Wisteria 12-27) the row's name is the one in `joined`, whatever the first switch is called."""
    from sprigcast.app.settings_dialog import SettingsDialog

    cls = pop_up("live_count")._cls
    monkeypatch.setattr(cls, "labels", {**cls.labels, "twitch": "Twitch"})
    dialog = SettingsDialog("Live Count", dict(cls.defaults), dict(cls.defaults), None, cls=cls,
                            collection=SimpleNamespace(scenes=[], sources=[], bloom_key=lambda i: i))
    assert dialog.rows["twitch"].label.text() == "Count From"
    dialog.close()


def test_the_timer_is_one_pill(pop_up):
    dialog = pop_up("stream_timer", mode="stopwatch")
    assert dialog.values()["mode"] == "stopwatch"
    dialog.fields["mode"].set_value("countdown")
    dialog._follow()
    assert dialog.values()["mode"] == "countdown" and not dialog.rows["minutes"].isHidden()


def test_ad_break_warns_with_a_number_box(pop_up):
    dialog = pop_up("ad_break", lead=60)
    box = dialog.fields["lead"]
    assert (box.minimum(), box.maximum(), box.value()) == (15, 300, 60)
    assert not dialog.rows["lead"].findChildren(QSlider)


def test_style_is_in_quick_start_and_follows_the_tiles(pop_up):
    dialog = pop_up("audio_visualizer")
    name, look = next((n, v) for n, v in dialog.looks.items() if v["style"] != dialog.values()["style"])
    assert "style" in dialog.rows
    dialog._use_look(look)
    assert dialog.values()["style"] == look["style"], name


@pytest.mark.parametrize("stem,key", [("video_requests", "per_viewer"), ("emote_wall", "on_screen"),
                                      ("slide_show", "seconds"), ("sponsors", "seconds"), ("text_to_speech", "speed"),
                                      ("audio_visualizer", "bars")])
def test_quick_start_numbers_are_boxes_in_their_range(pop_up, stem, key):
    dialog = pop_up(stem)
    least, most = dialog.ranges[key][:2]
    box = dialog.fields[key]
    assert (box.minimum(), box.maximum()) == (least, most) and type(dialog.values()[key]) is type(dialog.defaults[key])
    assert not dialog.rows[key].findChildren(QSlider)


def test_death_count_is_nudged(pop_up):
    from PySide6.QtWidgets import QPushButton

    dialog = pop_up("death_count", count=7)
    less, more = dialog.rows["count"].findChildren(QPushButton)
    more.click()
    assert dialog.values()["count"] == 8
    less.click()
    less.click()
    assert dialog.values()["count"] == 6


def test_a_number_that_can_be_off_has_a_switch(pop_up, qapp):
    """(user 2026-12-27 "it ask for numbers so having off makes no sense") no word in the box: a switch over it."""
    dialog = pop_up("pinned", unpin_after=0)  # as a garden saved before opens
    dialog.show()
    box, row = dialog.fields["unpin_after"], dialog.rows["unpin_after"]
    assert not row.switch.isChecked() and not box.isVisibleTo(row) and dialog.values()["unpin_after"] == 0
    row.switch.setChecked(True)
    assert box.isVisibleTo(row) and dialog.values()["unpin_after"] == 5 and box.minimum() == 1
    box.setValue(12)
    row.switch.setChecked(False)
    assert dialog.values()["unpin_after"] == 0 and not box.isVisibleTo(row)
    row.switch.setChecked(True)
    assert dialog.values()["unpin_after"] == 12  # as you had it


@pytest.mark.parametrize("stem, key", [("pinned", "unpin_after"), ("sponsors", "every_minutes"), ("video_requests", "show_for"),
                                       ("break_guard", "every"), ("break_guard", "limit"), ("live_captions", "words_per_line")])
@pytest.mark.parametrize("saved", [0, 9])
def test_each_switch_keeps_what_was_saved(pop_up, stem, key, saved):
    dialog = pop_up(stem, **{key: saved})
    assert dialog.rows[key].switch.isChecked() == bool(saved) and dialog.values()[key] == saved


def test_every_lists_add_is_the_same_plain_green_one():
    """(user 2026-12-27 "this add looks clunky"; Petal 2026-12-30: Goal Tracker's was still grey) the lists' Add is
    the shared green plus and "Add", with its full words as the tip; a button that saves keeps its raised pill."""
    from sprigcast.app import step_controls
    from sprigcast.app.socials_editor import SocialsEditor
    from sprigcast.store import socials

    for add in (step_controls.add_button("Add a Goal"), step_controls.LineRows("one", "Add a Message").add,
                SocialsEditor("", socials).add):
        assert add.objectName() == "plusButton" and add.text() == "Add" and add.toolTip().startswith("Add a ")
    save = step_controls.raised_button("Save as Outfit")
    assert save.objectName() != "plusButton" and save.text() == "+ Save as Outfit"
