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
    from sprigcast.app.automod_page import AutoModPage

    p = AutoModPage()
    yield p
    p._keep_later.stop()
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
    assert page.lists["words"].isHidden() and "(20)" in page.show_words.text()  # hateful words: hidden until asked
    page.show_words.click()
    assert not page.lists["words"].isHidden() and page.show_words.isHidden()
    page.lists["words"].setPlainText("toad\nnewt")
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
    assert page.act.isChecked() and page.action.isEnabled()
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
    assert "bot_phrases" in page.lists and "streamboo" in page.lists["bot_phrases"].toPlainText()
    page.lists["bot_phrases"].setPlainText("streamboo")
    page.keep()
    assert automod.one().get()["bot_phrases"] == ["streamboo"]
    # Root's missing()/bans()/undo(), as the page uses them
    monkeypatch.setattr(automod.AutoMod, "missing", lambda self, key: [
        w for w in automod.DEFAULTS.get(key, []) if w not in self.settings.get(key, [])], raising=False)
    undone = []
    monkeypatch.setattr(automod.AutoMod, "bans", lambda self: [
        {"id": "b1", "when": 0, "platform": "kick", "user": "botliva_42", "rule": "bot", "text": "bot liva"}],
        raising=False)
    monkeypatch.setattr(automod.AutoMod, "undo", lambda self, ban_id: undone.append(ban_id) or True, raising=False)
    page.run = lambda job, back: back(job(), None)
    page.fill()
    assert not page.add_missing.isHidden() and "Add Missing Defaults" in page.add_missing.text()
    page.add_missing.click()
    assert one.get()["bot_phrases"][0] == "streamboo" and "botliva" in one.get()["bot_phrases"]
    assert page.add_missing.isHidden()
    assert not page.recent.isHidden() and "(1)" in page.recent.text()
    from sprigcast.app.automod_page import BansDialog

    pop = BansDialog(one.bans(), page.run, page.say, page)
    assert len(pop.undo_buttons) == 1
    pop.undo_buttons[0].click()
    assert undone == ["b1"] and pop.undo_buttons[0].text() == "Unbanned"
