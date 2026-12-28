"""Tools → Chat Bot → Auto Mod (user 2026-12-13 "auto mod features in the chat bot like streambridge, so if a bot
account send a message to my channel i can auto ban them", "just overall moderation features", "for the three
platforms"): the page shows Root's chat/automod.py settings, keeps changes, asks before acting on the platform, and
Try It checks a typed line."""

import pytest

pytest.importorskip("PySide6.QtWidgets")
chat_bot = pytest.importorskip("sprigcast.chat_bot")


@pytest.fixture
def page(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.chat import automod

    QApplication.instance() or QApplication([])
    monkeypatch.setitem(automod._ONE, "it", automod.AutoMod(path=None))
    from sprigcast.chat import follow_flood

    monkeypatch.setitem(follow_flood._ONE, "it", follow_flood.FollowFlood(path=None))
    from sprigcast.app.automod_page import AutoModPage

    p = AutoModPage()
    yield p
    p._keep_later.stop()
    p._flood_later.stop()
    p.deleteLater()


def test_it_shows_the_settings_and_keeps_changes(page):
    from sprigcast.chat import automod

    assert not page.on.isChecked() and not page.act.isChecked()
    assert page.switches["bot"].isChecked() and not page.switches["caps"].isChecked()
    assert page.places.places() == ["twitch", "kick", "youtube"]
    assert not page.numbers["max_links"].isEnabled()  # its rule is off
    page.on.setChecked(True)
    page.switches["caps"].setChecked(True)
    page.numbers["caps_percent"].setValue(80)
    page.places.chips["kick"].setChecked(False)
    assert "(20)" in page.list_buttons["words"].text()  # hateful words: only ever shown in their pop-up
    page.lists["words"] = ["toad", "newt"]
    assert page.numbers["caps_percent"].isEnabled() and page._keep_later.isActive()
    page.keep()
    kept = automod.one().get()
    assert kept["on"] and kept["rules"]["caps"] and kept["caps_percent"] == 80
    assert kept["places"] == ["twitch", "youtube"] and kept["words"] == ["toad", "newt"]


def test_acting_on_the_platform_is_asked_first(page, monkeypatch):
    from sprigcast.app import message

    answers = [False]
    monkeypatch.setattr(message, "confirm", lambda *a, **k: answers[0])
    assert not page.action.isEnabled()  # what a line gets matters only once it acts
    page.act.setChecked(True)
    assert not page.act.isChecked()  # Not Now
    answers[0] = True
    page.act.setChecked(True)
    assert page.act.isChecked() and not page.action.isEnabled()  # the ladder decides while it's on...
    assert not page.warning.isHidden()  # ...and its first step is the warning
    page.offender.setChecked(False)
    assert page.action.isEnabled() and page.wanted()["ladder"] is False
    page.action.setCurrentIndex(page.action.findData("timeout"))
    assert not page.timeout_row.isHidden() and page.warning.isHidden()
    page.action.setCurrentIndex(page.action.findData("warn"))
    assert page.timeout_row.isHidden() and not page.warning.isHidden()


def test_try_it_names_the_rules_a_line_breaks(page, monkeypatch):
    from sprigcast.app import message

    page.try_line.setPlainText("hello garden")
    assert page.verdict.text().startswith("Passes")
    page.try_line.setPlainText("cheap viewers at bigfollows.com")
    assert "spam bot" in page.verdict.text() and "Only Hide It on Stream" in page.verdict.text()
    monkeypatch.setattr(message, "confirm", lambda *a, **k: True)
    page.act.setChecked(True)
    page.try_it()
    assert "Ban Them" in page.verdict.text()  # spam bots ban at once
    assert "matched" in page.counts.text()


def test_the_chat_bot_window_has_the_tab(monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import chat_bot_window
    from sprigcast.chat import automod

    QApplication.instance() or QApplication([])
    monkeypatch.setitem(automod._ONE, "it", automod.AutoMod(path=None))
    monkeypatch.setattr(chat_bot, "_bot_tokens", lambda: None)
    w = chat_bot_window.ChatBotWindow(None, run=lambda job, back: back(None, None), page="automod")
    try:
        assert chat_bot_window.PAGES[-1] == ("automod", "Auto Mod") and w.pages.currentWidget() is w.automod
    finally:
        w._keep_later.stop()
        w.deleteLater()


def test_the_spam_bot_list_shows_adds_missing_defaults_and_bans_undo(page, monkeypatch):
    """User 2026-12-15: "check all the known bot account phrases and add them as a default list n ban them when
    read in chat": the list is on the page to edit, newer defaults can be put back, and each ban has Undo."""
    from sprigcast.chat import automod

    one = automod.one()
    assert "streamboo" in page.lists["bot_phrases"] and "Edit List" in page.list_buttons["bot_phrases"].text()
    # Root's missing()/bans()/undo(), as the page uses them
    monkeypatch.setattr(automod.AutoMod, "missing", lambda self, key: [
        w for w in automod.DEFAULTS.get(key, []) if w not in self.settings.get(key, [])], raising=False)
    undone = []
    monkeypatch.setattr(automod.AutoMod, "bans", lambda self: [
        {"id": "b1", "when": 0, "platform": "kick", "user": "botliva_42", "rule": "bot", "text": "bot liva"}],
        raising=False)
    monkeypatch.setattr(automod.AutoMod, "undo", lambda self, ban_id: undone.append(ban_id) or True, raising=False)
    page.run = lambda job, back: back(job(), None)
    page.lists["bot_phrases"] = ["streamboo"]
    page.keep()
    page.fill()
    assert one.get()["bot_phrases"] == ["streamboo"] and "(1)" in page.list_buttons["bot_phrases"].text()
    assert not page.recent.isHidden() and "(1)" in page.recent.text()
    from sprigcast.app.automod_page import BansDialog

    pop = BansDialog(one.bans(), page.run, page.say, page)
    assert len(pop.undo_buttons) == 1
    pop.undo_buttons[0].click()
    assert undone == ["b1"] and pop.undo_buttons[0].text() == "Unbanned"


def test_edit_list_pop_up_adds_finds_takes_away_and_puts_back_defaults(page, monkeypatch):
    """User 2026-12-15: "edit list button that brings up a pop up that can enter the list properly"."""
    from sprigcast.app import automod_page

    d = automod_page.ListDialog("Spam Bot Lines", "", ["streamboo"], ["dogehype", "streamboo"])
    d.entry.setText("bigfollows, bot liva")
    d.add_typed()
    assert d.words() == ["streamboo", "bigfollows", "bot liva"] and d.entry.text() == ""
    assert not d.defaults.isHidden() and "(1)" in d.defaults.text()
    d.add_defaults()
    assert d.words()[-1] == "dogehype" and d.defaults.isHidden()
    d.take("bigfollows")
    assert "bigfollows" not in d.words() and "3 on the list" in d.count.text()
    d.find.setText("liva")
    assert d.row_widgets["streamboo"].isHidden() and not d.row_widgets["bot liva"].isHidden()
    # Save on the page keeps it at once
    monkeypatch.setattr(automod_page, "ListDialog", lambda *a, **k: d)
    from sprigcast.app import modal

    monkeypatch.setattr(modal, "modal", lambda dialog: True)
    page.edit_list("bot_phrases")
    from sprigcast.chat import automod

    assert automod.one().get()["bot_phrases"] == d.words()


def test_follow_floods_card_shows_and_keeps_its_settings(page, monkeypatch):
    """(user 2026-12-19 "auto mod ... spam bots and mass follows") Fir's chat/follow_flood.py in its own card:
    on with 15 follows in 30 s, held, the two Twitch steps off; Remove is asked first; the last flood is named."""
    from sprigcast.app import message
    from sprigcast.chat import follow_flood

    sw, nums = page.flood_switches, page.flood_numbers
    assert sw["enabled"].isChecked() and sw["hold"].isChecked()
    assert not sw["shield"].isChecked() and not sw["remove"].isChecked()
    assert nums["count"].value() == 15 and nums["window_s"].value() == 30 and nums["quiet_s"].value() == 300
    assert not page.flood_new_row.isEnabled()  # its switch is off
    assert "No follow floods" in page.flood_last.text()
    answers = [False]
    monkeypatch.setattr(message, "confirm", lambda *a, **k: answers[0])
    sw["remove"].setChecked(True)
    assert not sw["remove"].isChecked()  # Not Now
    answers[0] = True
    sw["remove"].setChecked(True)
    nums["count"].setValue(25)
    sw["shield"].setChecked(True)
    assert page.flood_new_row.isEnabled() and page._flood_later.isActive()
    page.keep_floods()
    kept = follow_flood.one().get()
    assert kept["remove"] and kept["shield"] and kept["count"] == 25
    sw["enabled"].setChecked(False)
    assert not sw["hold"].isEnabled() and not page.flood_row.isEnabled()
    follow_flood.one().last = {"platform": "twitch", "follows": 42, "started": 0, "ended": 1}
    page.fill_floods()
    assert "42 follows on Twitch" in page.flood_last.text()
    # (Dew, 0.7) one going on now comes first: it's why alerts are quiet
    monkeypatch.setattr(follow_flood.one(), "status", lambda: {"flood": {"twitch": {"follows": 34, "since_s": 9}},
                                                               "last": {"platform": "twitch", "follows": 42}})
    follow_flood.one().settings["hold"] = True
    page._say_floods()
    assert page.flood_last.text() == "Holding follows on Twitch now: 34 so far"
    follow_flood.one().settings["hold"] = False
    page._say_floods()
    assert page.flood_last.text() == "Follow flood on Twitch now: 34 so far"
