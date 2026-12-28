"""Petal's seven-* drawings on Fir's Stream Helpers: the Raids & Ads tab, Check at Go Live with its Needs You rows,
and Ready-Made Commands as cards (a helper word's card turns its switch on)."""

from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtWidgets import QApplication

from sprigcast import chat_aids, chat_bot


def _app():
    QCoreApplication.setOrganizationName("SprigCastHelpersTest")
    app = QApplication.instance() or QApplication([])
    QSettings().clear()
    return app


def _fake_helpers(monkeypatch, **on):
    kept = dict(chat_bot.helpers())
    kept.update(on)
    saved = []

    def keep(**values):
        saved.append(values)
        kept.update({k: (chat_aids.TEXTS.get(k) if v is None else v) for k, v in values.items()})
        return dict(kept)

    monkeypatch.setattr(chat_bot, "helpers", lambda: dict(kept))
    monkeypatch.setattr(chat_bot, "set_helpers", keep)
    return kept, saved


def test_raids_tab_switches_and_gray(monkeypatch):
    _app()
    from sprigcast import community
    from sprigcast.app.chat_messages import RaidsTab

    monkeypatch.setattr(community, "_account", lambda *a, **k: {"login": "cozyfern"})
    kept, saved = _fake_helpers(monkeypatch)
    tab = RaidsTab()
    tab.show_settings()
    assert all(not s.isChecked() for s in tab.switches.values())  # everything starts off
    assert not tab.numbers["raid_shoutout_least"].isEnabled()  # gray while Shout Them Out is off
    tab.switches["raid_shoutout"].setChecked(True)
    assert kept["raid_shoutout"] and tab.numbers["raid_shoutout_least"].isEnabled()
    tab.switches["ad_end_text"].setChecked(True)
    assert kept["ad_notices"] and kept["ad_end_text"]
    tab.switches["ad_end_text"].setChecked(False)
    assert kept["ad_end_text"] == "" and not kept["ad_notices"]
    tab.switches["ad_end_text"].setChecked(True)  # its words come back
    assert kept["ad_end_text"] == chat_aids.TEXTS["ad_end_text"]


def test_raids_tab_signed_out(monkeypatch):
    _app()
    from sprigcast import community
    from sprigcast.app.chat_messages import RaidsTab

    monkeypatch.setattr(community, "_account", lambda *a, **k: None)
    _fake_helpers(monkeypatch)
    tab = RaidsTab()
    tab.show_settings()
    assert not tab.out_line.isHidden() and all(c.isHidden() for c in tab.cards)


def test_go_live_rows_in_needs_you(monkeypatch):
    _app()
    from sprigcast.app import moderation_pages as mp

    aids = chat_aids.one()
    monkeypatch.setattr(aids, "_modes", ["slow"])
    left = []
    monkeypatch.setattr(aids, "leave_on", lambda key: left.append(key))
    rows = mp.needs_rows()
    assert rows[0]["kind"] == "golive" and rows[0]["user"] == "Slow Mode"
    assert mp.needs_count() >= 1
    mp.answer(rows[0], False)
    assert left == ["slow"]


def test_ready_made_cards(monkeypatch):
    _app()
    from sprigcast.app.ready_made import ReadyMadeDialog

    pop = ReadyMadeDialog(None, {"8ball"}, {"timers": True})
    assert not pop.cards["8ball"].isEnabled()  # Added
    pop.show_group("Mod Tools")
    assert not pop.cards["timer"].isEnabled()  # its switch is on: Added
    pop.cards["soall"].setChecked(True)
    pop.show_group("Fun")
    pop.cards["joke"].setChecked(True)
    assert pop.chosen() == ["joke"] and pop.chosen_switches() == ["group_shoutout"]
    assert pop.add_button.text().endswith("2")


def test_one_ad_notice_on_leaves_the_others_quiet(monkeypatch):
    """(Petal) turning on only A Minute Before saves the two off notices as empty lines."""
    _app()
    from sprigcast import community
    from sprigcast.app.chat_messages import RaidsTab

    monkeypatch.setattr(community, "_account", lambda *a, **k: {"login": "cozyfern"})
    kept, _saved = _fake_helpers(monkeypatch)
    tab = RaidsTab()
    tab.show_settings()
    tab.switches["ad_soon_text"].setChecked(True)
    assert kept["ad_notices"] and kept["ad_soon_text"]
    assert kept["ad_start_text"] == "" and kept["ad_end_text"] == ""
    tab.show_settings()  # read back: the off ones still show their words, switched off
    assert not tab.switches["ad_end_text"].isChecked()
    assert tab.texts["ad_end_text"].edit.text() == chat_aids.TEXTS["ad_end_text"]


def test_editing_an_off_notice_keeps_it_off(monkeypatch):
    _app()
    from sprigcast import community
    from sprigcast.app.chat_messages import RaidsTab

    monkeypatch.setattr(community, "_account", lambda *a, **k: {"login": "cozyfern"})
    kept, _saved = _fake_helpers(monkeypatch)
    tab = RaidsTab()
    tab.show_settings()
    tab.switches["ad_soon_text"].setChecked(True)
    edit = tab.texts["ad_end_text"]
    edit.edit.setText("Back to the stream!")
    edit._done()
    assert kept["ad_end_text"] == ""  # still off: not said
    tab.switches["ad_end_text"].setChecked(True)
    assert kept["ad_end_text"] == "Back to the stream!"
