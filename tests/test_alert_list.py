"""(0.8 flat, Petal pc-08 set 14) Alerts' settings as one list of alerts (app/alert_list.py)."""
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


def test_every_alert_is_in_one_list_and_nothing_is_lost(form):
    from sprigcast.app import alert_list
    from sprigcast.store import alerts

    d = form
    assert d.tabs is None and d._unbuilt  # no tabs; most cards wait for their alert
    keys = list(d._list_rows)
    assert keys[0] == "All Alerts" and "follow_on" in keys and "youtube_cheer_on" in keys
    assert d._list_key == "follow_on" and d._list_rows["follow_on"].isChecked()  # the first alert opens
    assert d.preview_focus == "twitch:follow"
    before = d.values()
    for key in keys:
        alert_list.pick(d, key)
    hidden = {t for t in d._list_cards if t.startswith("TikTok ")} if "TikTok" in d.unregistered else set()
    # every card of every alert shown was placed, and says the same (TikTok has no rows off Windows, as it had no tab)
    assert set(d._unbuilt) <= hidden and d.values() == before
    assert set(d._list_cards) - d._list_placed == hidden  # none left without a home
    bars = [bar.text() for bar, _i, _f, _fold in d._list_pages["cheer_on"].sections]
    assert bars == ["Picture", "Words", "Sound and Motion", "Fonts and Colors", "Exact Bits"]
    assert len(alerts.LISTED) == 1 + len(alerts.PLACE_KINDS)


def test_the_list_switch_is_the_alerts_own(form):
    from sprigcast.app import alert_list

    d = form
    row = d._list_rows["raid_on"]
    row.switch.setChecked(False)
    assert d.values()["raid_on"] is False
    alert_list.pick(d, "raid_on")
    QApplication.processEvents()
    # off: the Preview still shows the picked alert, faint, and there's nothing to play
    assert d.preview_focus == "twitch:raid" and d.preview.faded and not d.play.isEnabled()
    assert not d._list_pages["raid_on"].off_note.isHidden()
    d.fields["raid_on"].setChecked(True)
    d._show_rows()
    assert row.switch.isChecked() and d.preview_focus == "twitch:raid" and d.play.isEnabled()
    assert not d.preview.faded
    alert_list.pick(d, "All Alerts")  # the Preview keeps the last alert
    assert d.preview_focus == "twitch:raid"


def test_copy_look_copies_fonts_and_colors_without_making_every_card(form):
    from sprigcast.app import alert_list

    d = form
    waiting = len(d._unbuilt)
    alert_list._copy_look(d)
    values = d.values()
    assert values["kick_sub_text_fill_color"] == "#ff8800" and values["youtube_resub_own_look"] is True
    assert values["youtube_resub_card_color"] == "#3b1d5ae6"
    assert values["raid_text"] == "{name} is here!"  # words, pictures and sounds stay each alert's own
    assert len(d._unbuilt) == waiting and not d.copied.isHidden()
    alert_list.pick(d, "kick_sub_on")  # made now: its boxes show what was copied
    assert d.fields["kick_sub_text_fill_color"].text() == "#ff8800" and d.values() == values
