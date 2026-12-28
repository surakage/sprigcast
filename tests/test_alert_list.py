"""(Petal plugins10, user "Looks good" 2026-12-27) Alerts' settings: a step per place, its alerts one list, each opening
to its own rows (app/event_list.py)."""
import pytest
from PySide6.QtWidgets import QApplication


@pytest.fixture
def form():
    app = QApplication.instance() or QApplication([])  # (held: one made here must outlive the pop-up)
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.app.source_preview import SampleGrab
    from sprigcast.store.alerts import AlertsSource as cls

    settings = {**cls.defaults, "raid_text": "{name} is here!", "follow_text_fill_color": "#ff8800",
                "follow_own_look": True, "follow_card_color": "#3b1d5ae6"}
    dialog = SettingsDialog("Alerts", dict(cls.defaults), settings, None, cls=cls, grab=SampleGrab(cls))
    yield dialog
    dialog.deleteLater()
    app.processEvents()


def _lists(dialog):
    return {title: frame.event_list for title, frame in dialog.step_cards.items() if getattr(frame, "event_list", None)}


def test_every_alert_is_on_its_places_list_and_nothing_is_lost(form):
    from sprigcast.store import alerts

    d = form
    lists = _lists(d)
    assert {alerts.PLACE_NAMES[p] for p in alerts.PLACE_KINDS} == set(lists)
    assert sum(len(el.rows) for el in lists.values()) == sum(len(kinds) for kinds in alerts.PLACE_KINDS.values())
    before = d.values()
    # the font's own file goes with Font; the old badge switch has had no box since the medallion
    assert set(before) - {"font_file"} == set(alerts.AlertsSource.defaults) - {"show_badge"}
    made = len(dict.keys(d.fields))
    assert made < len(before) / 2  # an alert's own page waits until it's opened
    for el in lists.values():
        for i in range(len(el.events)):
            el.open(i)
    assert len(dict.keys(d.fields)) > made and d.values() == before
    bits = next(e for e in lists["Twitch"].events if e["on"] == "cheer_on")
    assert {k for k in before if k.startswith("cheer_")} <= {bits["on"], bits["text"], bits["sound"], *bits["keys"],
                                                             *bits["more"]}


def test_the_list_switch_is_the_alerts_own(form):
    d = form
    twitch = _lists(d)["Twitch"]
    at = next(i for i, e in enumerate(twitch.events) if e["on"] == "raid_on")
    assert twitch.rows[at].switch is d.fields["raid_on"]
    twitch.rows[at].switch.setChecked(False)
    assert d.values()["raid_on"] is False
    twitch.open(at)
    assert d.preview_focus == "twitch:raid"


def test_copy_look_copies_fonts_and_colors_without_making_every_page(form):
    d = form
    twitch = _lists(d)["Twitch"]
    d.step_stack.setCurrentIndex(next(i for i, t in enumerate(d.step_cards) if t == "Twitch"))
    assert d.copy_look.isHidden()  # only while an alert is open
    twitch.open(next(i for i, e in enumerate(twitch.events) if e["on"] == "follow_on"))
    assert not d.copy_look.isHidden()
    made = len(dict.keys(d.fields))
    d.copy_look.click()
    values = d.values()
    assert values["kick_sub_text_fill_color"] == "#ff8800" and values["youtube_resub_own_look"] is True
    assert values["youtube_resub_card_color"] == "#3b1d5ae6"
    assert values["raid_text"] == "{name} is here!"  # words, pictures and sounds stay each alert's own
    assert len(dict.keys(d.fields)) == made and not d.copied.isHidden()
    kick = _lists(d)["Kick"]
    kick.open(next(i for i, e in enumerate(kick.events) if e["on"] == "kick_sub_on"))  # its boxes show the copy
    assert d.fields["kick_sub_text_fill_color"].text() == "#ff8800" and d.values() == values
    twitch.back()
    assert d.copy_look.isHidden()
