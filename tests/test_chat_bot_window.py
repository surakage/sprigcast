"""Tools → Chat Bot (V1, user 2026-12-08): commands made and changed in the window, timed messages and points kept
as you change them, the leaderboard, and the bot's sign-in by code."""

import pytest

chat_bot = pytest.importorskip("sprigcast.chat_bot")


@pytest.fixture
def window(monkeypatch):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastChatBotTest")
    QSettings().clear()
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {"catch": "Critter Catch"})
    monkeypatch.setattr(chat_bot, "_bot_tokens", lambda: None)
    data = chat_bot.defaults()
    data["commands"] = [{"name": "lurk", "reply": "{user} is lurking", "places": ["twitch"], "cooldown_s": 10}]
    chat_bot.save(data, taken={})

    def run(job, back):
        try:
            back(job(), None)
        except Exception as exc:  # noqa: BLE001
            back(None, exc)

    from sprigcast.app.chat_bot_window import ChatBotWindow

    w = ChatBotWindow(None, run=run)
    yield w
    w._keep_later.stop()
    w.deleteLater()


def test_it_opens_on_commands_with_the_first_one_picked(window):
    assert window.pages.currentIndex() == 1
    assert window.picked == "lurk" and window.name.text() == "lurk"
    assert window.reply_count.text() == f"17 / {chat_bot.REPLY_MAX}"
    assert not window.cost_row.isVisible() and window.cost_row.isHidden()  # points are off by default


def test_add_a_command_test_it_and_apply(window):
    window.pick("")
    assert window.edit_title.text() == "New Command" and window.delete_button.isHidden()
    window.name.setText("!Discord")
    window.aliases.setText("dc, !invite")
    window.reply.setPlainText("Join us, {user}!")
    window.places.chips["kick"].setChecked(True)
    window.who.setCurrentIndex(window.who.findData("subscribers"))
    window._test_command()
    assert window.test_out.toPlainText() == "Join us, Moplet!"
    window._apply_command()
    saved = {c["name"]: c for c in chat_bot.load()["commands"]}
    assert saved["discord"]["aliases"] == ["dc", "invite"]
    assert saved["discord"]["places"] == ["twitch", "kick"] and saved["discord"]["who"] == "subscribers"
    assert window.picked == "discord" and set(window.rows) == {"discord", "lurk"}


def test_a_clash_with_a_plugin_is_said_under_the_editor(window):
    window.pick("")
    window.name.setText("catch")
    window.reply.setPlainText("hi")
    window._apply_command()
    assert "Critter Catch" in window.problem.text() and not window.problem.isHidden()
    assert [c["name"] for c in chat_bot.load()["commands"]] == ["lurk"]


def test_the_list_switch_turns_a_command_off(window):
    window.rows["lurk"].on.setChecked(False)
    assert chat_bot.load()["commands"][0]["enabled"] is False


def test_timed_messages_and_points_are_kept_as_you_change_them(window):
    window._add_timed()
    row = window.timed_rows.itemAt(0).widget()
    row.text_box.setText("Stay hydrated!")
    row.text_box.editingFinished.emit()
    window.every.setValue(20)
    window.points_on.setChecked(True)
    window.points_name.setText("Acorns")
    window._keep_settings()
    data = chat_bot.load()
    assert [i["text"] for i in data["timed"]["items"]] == ["Stay hydrated!"]
    assert data["timed"]["every_min"] == 20
    assert data["points"]["enabled"] and data["points"]["name"] == "Acorns"
    assert window.period.chip("points").text() == "Acorns" and not window.cost_row.isHidden()


def test_leaderboard_and_change_points(window):
    chat_bot.add_points("twitch:1", 50, "Moplet")
    window.show_page(4)
    assert window.leader_rows.count() == 2  # Moplet, then the stretch
    window.viewer.setEditText("Moplet")
    window.change.setValue(20)
    window._change_points(-1)
    assert chat_bot.points_of("twitch:1") == 30


def test_bot_sign_in_shows_the_code_then_the_account(window, monkeypatch):
    from types import SimpleNamespace

    code = SimpleNamespace(user_code="KQ7M-2XRD", verification_uri="https://www.twitch.tv/activate", interval=5,
                           expires_at=0)
    monkeypatch.setattr(chat_bot, "sign_in_bot", lambda platform="twitch": code)
    window.show_page(0)
    window._sign_in()
    assert window.code_words.text() == "KQ7M-2XRD" and not window.code_card.isHidden()
    monkeypatch.setattr(chat_bot, "poll_bot", lambda c: "slothbot")
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "slothbot")
    window.show()
    window._check_sign_in()
    assert window.code is None and window.code_card.isHidden()
    assert "slothbot" in window.account.text()
    window.close()


def test_youtube_and_kick_bots_sign_in_in_the_browser(window, monkeypatch):
    """YouTube and Kick (user 2026-12-08): the page opens in the browser, a worker waits, then the bot's name."""
    from types import SimpleNamespace

    from PySide6.QtGui import QDesktopServices

    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    flow = SimpleNamespace(url="https://accounts.google.com/o/oauth2/auth?x=1", service="youtube")
    monkeypatch.setattr(chat_bot, "sign_in_bot", lambda platform="twitch": flow)
    names = {"youtube": ""}
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": names.get(platform, ""))
    waiting = []
    window.run = lambda job, back: waiting.append((job, back))  # the worker answers later
    window.show_page(0)
    window._sign_in("youtube")
    row = window.bot_rows["youtube"]
    assert opened == [flow.url]
    assert "Waiting" in row.status.text() and not row.cancel.isHidden() and row.sign_in.isHidden()
    monkeypatch.setattr(chat_bot, "finish_bot", lambda f, cancelled=None: names.update(youtube="SlothBot") or
                        "SlothBot")
    job, back = waiting.pop()
    back(job(), None)
    assert row.status.text().endswith("SlothBot") and not row.sign_out.isHidden() and row.cancel.isHidden()
    assert "SlothBot" in window.sign_note.text()


def test_a_waiting_browser_sign_in_can_be_cancelled(window, monkeypatch):
    from types import SimpleNamespace

    from PySide6.QtGui import QDesktopServices

    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: None)
    monkeypatch.setattr(chat_bot, "sign_in_bot", lambda platform="twitch": SimpleNamespace(url="https://kick.com/x"))
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "")
    waiting = []
    window.run = lambda job, back: waiting.append((job, back))
    window._sign_in("kick")
    flow, cancelled = window.flows["kick"]
    window._cancel_sign_in("kick")
    assert cancelled.is_set() and "kick" not in window.flows
    _job, back = waiting.pop()
    back(None, RuntimeError("late"))  # the worker's late answer changes nothing
    assert window.sign_note.isHidden() and not window.bot_rows["kick"].sign_in.isHidden()
