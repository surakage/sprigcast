"""Tools → Chat Bot (V1, user 2026-12-08): commands made and changed in the window, timed messages and points kept
as you change them, the leaderboard, and the bot's sign-in by code."""

import pytest

chat_bot = pytest.importorskip("sprigcast.chat_bot")


def _page(key: str) -> int:
    from sprigcast.app.chat_bot_window import PAGES

    return next(i for i, (k, _w) in enumerate(PAGES) if k == key)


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
    assert window.shared == "{user} is lurking" and window.write_button.text() == "Edit Replies"
    assert not window.cost_row.isVisible() and window.cost_row.isHidden()  # points are off by default


def test_add_a_command_test_it_and_apply(window):
    window.pick("")
    assert window.edit_title.text() == "New Command" and window.delete_button.isHidden()
    window.name.setText("!Discord")
    window.aliases.setText("dc, !invite")
    window.places.chips["kick"].setChecked(True)
    window.shared, window.own = "Join us, {user}!", {"kick": "Kick crew, {user}!"}
    window.who.setCurrentIndex(window.who.findData("subscribers"))
    window._apply_command()
    saved = {c["name"]: c for c in chat_bot.load()["commands"]}
    assert saved["discord"]["aliases"] == ["dc", "invite"]
    assert saved["discord"]["places"] == ["twitch", "kick"] and saved["discord"]["who"] == "subscribers"
    assert saved["discord"]["reply"] == "Join us, {user}!" and saved["discord"]["replies"] == {"kick": "Kick crew, {user}!"}
    assert window.picked == "discord" and set(window.rows) == {"discord", "lurk"}


def test_a_clash_with_a_plugin_is_said_under_the_editor(window):
    window.pick("")
    window.name.setText("catch")
    window.shared = "hi"
    window._apply_command()
    assert "Critter Catch" in window.problem.text() and not window.problem.isHidden()
    assert [c["name"] for c in chat_bot.load()["commands"]] == ["lurk"]


def test_the_list_switch_turns_a_command_off(window):
    window.rows["lurk"].on.setChecked(False)
    assert chat_bot.load()["commands"][0]["enabled"] is False


def test_timed_messages_and_points_are_kept_as_you_change_them(window):
    window._add_timed()
    row = window.timed_rows.itemAt(1).widget()  # under its group's heading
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
    assert not window.cost_row.isHidden()
    window.show_page(_page("leaders"))  # (made the first time it opens)
    assert window.period.chip("points").text() == "Acorns"


def test_leaderboard_and_change_points(window):
    chat_bot.add_points("twitch:1", 50, "Moplet")
    window.show_page(_page("leaders"))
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


@pytest.fixture
def ignore_list(tmp_path, monkeypatch):
    from sprigcast import ignored

    path = tmp_path / "ignore-list.json"
    monkeypatch.setattr(ignored, "_path", lambda: path)
    monkeypatch.setattr(ignored, "_accounts", lambda now: ({"twitch": "slothbot"}, {}))
    ignored.forget()
    yield ignored
    ignored.forget()


def test_ignore_list_tab_adds_and_removes_names(window, ignore_list):
    """(mockup "Ignore List") your bot first with no Remove, names you add after, for one place or All."""
    window.show_page(_page("ignore"))
    assert window.pages.currentIndex() == _page("ignore")
    assert window.ignore_rows.count() == 2  # your bot + the stretch
    window.ignore_name.setText("@PebbleTon_Alt")
    window._add_ignored()
    window.ignore_name.setText("kickbot_relay")
    window.ignore_place.set_value("kick")
    window._add_ignored()
    assert ignore_list.load()["names"] == [{"name": "pebbleton_alt", "place": ""},
                                           {"name": "kickbot_relay", "place": "kick"}]
    assert window.ignore_name.text() == "" and window.no_ignored.isHidden()
    window.ignore_name.setText("kickbot_relay")
    window._add_ignored()
    assert "already" in window.note.text()
    window._remove_ignored("pebbleton_alt", "")
    assert [n["name"] for n in ignore_list.load()["names"]] == ["kickbot_relay"]
    assert ignore_list.why("kick", "kickbot_relay") and not ignore_list.why("twitch", "kickbot_relay")


def test_ignore_list_switches_keep_at_once(window, ignore_list):
    window.show_page(_page("ignore"))
    assert window.known_bots.isChecked() and not window.own_account.isChecked()
    window.known_bots.setChecked(False)
    window.own_account.setChecked(True)
    data = ignore_list.load()
    assert data["known_bots"] is False and data["own_account"] is True


def test_chat_bot_opens_on_the_ignore_list(ignore_list):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app.chat_bot_window import ChatBotWindow

    w = ChatBotWindow(None, run=lambda job, back: back(None, None), page="ignore")
    assert w.pages.currentIndex() == _page("ignore") and w.tabs.group.checkedId() == _page("ignore")
    w._keep_later.stop()
    w.deleteLater()


def test_plugins_that_skip_ignored_accounts_link_to_the_list():
    from sprigcast.app.settings_dialog import uses_ignore_list
    from sprigcast.store.chat_walkers import ChatWalkersSource
    from sprigcast.store.countdown import CountdownSource

    assert uses_ignore_list(ChatWalkersSource)
    assert not uses_ignore_list(CountdownSource)


def test_the_replies_pop_up_has_a_box_per_place_with_its_limit():
    """(user 2026-12-13) "a pop up that shows each platform with its character limit, and fill them in
    separately"."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.chat_bot_window import RepliesDialog, split_texts

    QApplication.instance() or QApplication([])
    pop = RepliesDialog(None, {"twitch": "Hi {target}"}, ["twitch", "youtube"], "hug")
    assert list(pop.boxes) == ["twitch", "youtube"]
    assert pop.counts["twitch"].text() == "11 / 500" and pop.counts["youtube"].text() == "11 / 200"
    assert pop.previews["youtube"].text() == "Hi Fern"  # empty box: the first place's words, filled
    pop.boxes["youtube"].setPlainText("word " * 60)
    assert pop.counts["youtube"].text().endswith("2 messages") and pop.previews["youtube"].text().startswith("1. ")
    shared, own = split_texts(pop.texts(), ["twitch", "youtube"])
    assert shared == "Hi {target}" and own == {"youtube": ("word " * 60).strip()}
    pop.copy_from("twitch")
    assert split_texts(pop.texts(), ["twitch", "youtube"]) == ("Hi {target}", {})
    pop.deleteLater()


def test_kick_box_says_its_link_is_left_out(monkeypatch):
    """(Fir, owner's build 19 log) Kick refuses a link from a bot that isn't a moderator: the pop-up says so and
    shows what Kick gets."""
    import re

    from PySide6.QtWidgets import QApplication

    from sprigcast.app.chat_bot_window import RepliesDialog
    from sprigcast.chat import moderation

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(moderation, "kick_safe",
                        lambda text, drop: " ".join(re.sub(r"https?://\S+", "", text).split()), raising=False)
    pop = RepliesDialog(None, {"twitch": "Join us https://discord.gg/abc"}, ["twitch", "kick"], timed=True)
    assert not pop.kick_note.isHidden() and "Add Kick wording" in pop.kick_note.text()
    assert "https" not in pop.previews["kick"].text() and "https" in pop.previews["twitch"].text()
    pop.boxes["kick"].setPlainText("Join us in Discord, link in the panels")
    assert pop.kick_note.isHidden()
    pop.deleteLater()


def test_commands_sit_in_groups_that_fold_and_ready_made_ones_join_them(window, monkeypatch):
    """(user 2026-12-13) "ability to organize by type and ability to minimize and maximize type along with organizing
    them in alphabetical order" and "add preset commands like 8ball, hug, love"."""
    from sprigcast.app import chat_bot_window as m

    data, added = chat_bot.add_presets(chat_bot.load(), ["hug", "8ball", "lurk", "so"])
    assert added == ["hug", "8ball", "so"]  # !lurk is yours already
    assert window._keep(data)
    window.fill_commands()
    groups = [g for g, _ in chat_bot.grouped(window.data["commands"])]
    assert groups == ["", "Fun", "Mod Tools"]  # yours first, then A-Z
    order = [window.command_rows.itemAt(i).widget() for i in range(window.command_rows.count() - 1)]
    assert [getattr(w, "command", {}).get("name") for w in order if isinstance(w, m.CommandRow)] \
        == ["lurk", "8ball", "hug", "so"]
    fun = window.command_groups["Fun"]
    fun.click()
    assert window.rows["hug"].isHidden() and "Fun" in m._folded("commands")
    window.fill_commands()
    assert window.rows["hug"].isHidden()  # remembered
    window.command_groups["Fun"].click()
    assert not window.rows["hug"].isHidden()
    so = next(c for c in window.data["commands"] if c["name"] == "so")
    assert so["action"] == "shoutout" and so["who"] == "moderators"
    window.pick("so")
    assert window.group.currentText() == "Mod Tools" and window.action.currentData() == "shoutout"
    window.group.setEditText("Shout-Outs")
    window._apply_command()
    assert next(c for c in chat_bot.load()["commands"] if c["name"] == "so")["group"] == "Shout-Outs"


def test_the_ready_made_pop_up_marks_what_you_have():
    from PySide6.QtWidgets import QApplication

    from sprigcast.app.ready_made import ReadyMadeDialog

    QApplication.instance() or QApplication([])
    pop = ReadyMadeDialog(None, {"lurk"})
    pop.show_group("Chat Basics")
    assert not pop.cards["lurk"].isEnabled() and pop.chosen() == []
    assert not pop.add_button.isEnabled()
    pop.show_group("Fun")
    pop.cards["hug"].setChecked(True)
    pop.cards["love"].setChecked(True)
    assert pop.chosen() == ["hug", "love"] and pop.add_button.text() == "Add 2"
    pop.deleteLater()


def test_apply_remakes_only_the_saved_row(window):
    """(Dew, build 15: Apply froze 0.8 s rebuilding every row) the same name and group: only its row is made again."""
    window.pick("")
    window.name.setText("discord")
    window.shared = "Join us"
    window._apply_command()
    others = {n: r for n, r in window.rows.items() if n != "lurk"}
    window.pick("lurk")
    old = window.rows["lurk"]
    window.cooldown.setValue(42) if hasattr(window, "cooldown") else None
    window._apply_command()
    assert window.rows["lurk"] is not old and window.picked == "lurk"
    assert all(window.rows[n] is r for n, r in others.items())  # the other rows were kept
    assert window.command_rows.indexOf(window.rows["lurk"]) >= 0 and window.command_rows.indexOf(old) < 0
    window.name.setText("lurker")  # a new name moves it: the list is filled again
    window._apply_command()
    assert "lurker" in window.rows and "lurk" not in window.rows


def test_the_games_tab_saves_the_points_games(window):
    """(user 2026-12-17) Tools → Chat Bot → Games: games on, a bet range and a renamed game word are kept."""
    window.show_page(_page("games"))
    window.games_on.setChecked(True)
    window.min_bet.setValue(25)
    window.max_bet.setValue(500)
    window.game_words["slots"].setText("!spin")
    window.game_switches["pot"].setChecked(False)
    window._keep_settings()
    games = chat_bot.load()["games"]
    assert games["enabled"] and games["min_bet"] == 25 and games["max_bet"] == 500
    assert games["words"]["slots"] == "spin" and not games["on"]["pot"]


def test_the_levels_tab_shares_rates_and_titles_and_has_a_tab_per_place(window):
    """(user 2026-12-20, 0.7) Levels: XP rate and titles shared, each place on its own tab, VIP only on Twitch."""
    from sprigcast.app.chat_bot_window import LEVEL_TABS

    window.show_page(_page("levels"))
    for i, (key, _words) in enumerate(LEVEL_TABS):  # each tab shows its own place's page
        window.level_tabs.chip(key).click()
        assert window.level_stack.currentIndex() == i
    assert window.level_places["twitch"].vip is not None
    assert window.level_places["kick"].vip is None and window.level_places["youtube"].vip is None
    window.levels_on.setChecked(True)
    window.level_rates["per_message"].setValue(7)
    window._add_title_row({"level": 3, "title": "Leaf"})
    window.level_places["twitch"].vip.setValue(25)
    window.level_places["kick"].on.setChecked(False)
    window._keep_settings()
    levels = chat_bot.load()["levels"]
    assert levels["enabled"] and levels["per_message"] == 7
    assert {"level": 3, "title": "Leaf"} in levels["titles"]
    assert levels["platforms"]["twitch"]["vip_level"] == 25
    assert not levels["platforms"]["kick"]["enabled"] and "vip_level" not in levels["platforms"]["kick"]


def test_the_tabs_sit_on_two_rows_and_still_pick_their_page(window):
    """(user 2026-12-20 "have this in two lines offset so it does not clip or get too long") every tab is on one
    of the two rows, once, and a click on either row shows its own page."""
    from sprigcast.app.chat_bot_window import PAGES, TAB_ROWS

    keys = [key for key, _words in PAGES]
    placed = [key for row in TAB_ROWS for key in row if key in keys]
    assert sorted(placed) == sorted(keys)
    for key in ("timed", "games"):
        window.tabs.group.button(_page(key)).click()
        assert window.pages.currentIndex() == _page(key)


def test_a_refused_line_shows_in_amber_on_its_row(window, monkeypatch):
    from sprigcast import chat_bot
    from sprigcast.app import chat_bot_window as cbw

    name = next(iter(window.rows))
    key = window.data["timed"]["items"][0]["id"] if window.data["timed"]["items"] else None
    refused = {f"command:{name}": {"kick": "Kick doesn't take links from the bot here."}}
    if key:
        refused[f"timer:{key}"] = {"kick": "Kick doesn't take links from the bot here."}
    monkeypatch.setattr(chat_bot, "refusals", lambda: refused, raising=False)
    window.show_refused()
    row = window.rows[name]
    assert not row.refused.isHidden()
    assert row.refused.toolTip() == "Kick refused the last one: Kick doesn't take links from the bot here."
    assert row.refused.text().startswith("Kick")  # cut to the row with "…" (the window is not shown here)
    assert row.height() > cbw.CommandRow.HIGH
    if key:
        window.fill_timed()
        assert not window.timed_by_id[key].refused.isHidden()
    monkeypatch.setattr(chat_bot, "refusals", lambda: {}, raising=False)
    window.show_refused()
    assert row.refused.isHidden() and row.height() == cbw.CommandRow.HIGH


def test_a_command_also_answers_when_chat_says_a_phrase(window):
    """(24/7 stream) Says phrases and their wait are edited under the command and kept with it."""
    assert not window.says_wait_col.isEnabled()  # no phrase yet: its wait is greyed
    window.says.setText("What Game Is This?, which game")
    window.says.textEdited.emit(window.says.text())
    assert window.says_wait_col.isEnabled()
    window.says_wait.setValue(120)
    window._apply_command()
    saved = next(c for c in chat_bot.load()["commands"] if c["name"] == "lurk")
    assert saved["says"] == ["what game is this", "which game"] and saved["says_cooldown_s"] == 120
    window.pick("")
    assert window.says.text() == "" and window.says_wait.value() == chat_bot.SAYS_COOLDOWN_S
    window.pick("lurk")
    assert window.says.text() == "what game is this, which game" and window.says_wait.value() == 120


def test_first_time_hello_and_thank_yous_are_kept(window):
    """(24/7 stream) the Bot Account tab's hello for first-time chatters, and a thank-you line per event kind
    (an empty line skips that kind)."""
    window.show_page(_page("account"))
    assert window.first_text.isHidden() and window.thanks_box.isHidden()  # both off by default
    window.first_on.setChecked(True)
    window.first_text.setText("Hi {user}, welcome!")
    window.thanks_on.setChecked(True)
    assert not window.thanks_box.isHidden() and set(window.thanks_text) == set(chat_bot.THANKS_KINDS)
    window.thanks_text["raid"].setText("")
    window._keep_settings()
    data = chat_bot.load()
    assert data["first"] == {"enabled": True, "text": "Hi {user}, welcome!"}
    assert data["thanks"]["enabled"] and data["thanks"]["raid"] == ""
    assert data["thanks"]["follow"] == chat_bot.THANKS_TEXT["follow"]


def test_a_new_command_answers_as_the_bot_only_while_one_is_signed_in(window, monkeypatch):
    """(user 2026-12-19) a bot signed in: new commands answer as the bot; signed out: as your own account."""
    window.pick("")
    assert window.send_as.currentData() == "main" and window.draft()["send_as"] == "main"
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "mybot" if platform == "twitch" else "")
    window.pick("")
    assert window.send_as.currentData() == "bot"


def test_only_commands_is_made_when_it_opens_and_unopened_tabs_keep_their_settings(window):
    """(Mike export 2026-12-19-1721: Chat Bot held 7-11 s opening on a 4 GB PC) Bot Account, Timed Actions, Points
    and Games are made the first time their tab opens, filled from what's saved; a change elsewhere keeps theirs."""
    data = chat_bot.load()
    data["games"]["min_bet"], data["timed"]["every_min"], data["streak"]["enabled"] = 7, 23, False
    chat_bot.save(data, taken={})
    window.data = chat_bot.load()
    window.fill_all()
    assert set(window._made) == {"commands"}
    window.show_page(_page("points"))
    window.points_on.setChecked(True)
    window._keep_settings()
    kept = chat_bot.load()
    assert kept["points"]["enabled"] and kept["games"]["min_bet"] == 7
    assert kept["timed"]["every_min"] == 23 and not kept["streak"]["enabled"]
    assert set(window._made) == {"commands", "points"}
    window.show_page(_page("games"))
    window.show_page(_page("timed"))
    assert window.min_bet.value() == 7 and window.every.value() == 23
    assert not window.streak_on.isChecked()  # asked for: Bot Account is made then, filled the same way
    assert "account" in window._made


@pytest.mark.parametrize("snug", [False, True])
def test_a_long_list_keeps_its_rows_clear_of_the_scroll_bar(window, monkeypatch, snug):
    """The rows were 8 px wider than the list once it had a scroll bar: the switches were cut at the right."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import chat_bot_window

    data = chat_bot.load()
    data["commands"] = [{"name": f"cmd{i}", "reply": "hi", "places": ["twitch", "kick", "youtube"]} for i in range(30)]
    chat_bot.save(data, taken={})
    widths = (chat_bot_window.SNUG_W, chat_bot_window.SNUG_EDIT_W) if snug else (chat_bot_window.LIST_W,
                                                                                chat_bot_window.EDIT_W)
    monkeypatch.setattr(chat_bot_window, "_widths", lambda _parent: widths)
    w = chat_bot_window.ChatBotWindow(None, run=window.run)
    try:
        w.show()
        for _ in range(5):
            QApplication.processEvents()
        view = w.command_list.parentWidget()
        assert len(w.rows) == 30 and w.command_list.height() > view.height()
        assert w.command_list.width() <= view.width()
    finally:
        w.done(0)
        w.deleteLater()


@pytest.mark.parametrize("tikfinity_on", [False, True])
def test_points_can_be_given_in_tiktok_chat_through_tikfinity(window, monkeypatch, tikfinity_on):
    """(user 12-26, Violet's thread: Baskets bought with TikTok points) a TikTok switch on the Points page where
    TikFinity works, off by default, greyed with a note while Tools > TikFinity is off."""
    from sprigcast.chat import tikfinity

    monkeypatch.setattr(tikfinity, "SUPPORTED", True)
    monkeypatch.setattr(chat_bot, "owners", lambda now=None: {"tiktok": "tiktok:me"} if tikfinity_on else {})
    window.show_page(_page("points"))
    switch = window.point_places["tiktok"]
    assert not switch.isChecked()
    assert switch.isEnabled() is tikfinity_on
    assert (getattr(window, "tiktok_points_note", None) is not None) is not tikfinity_on
    assert [p for p in window.point_places] == ["twitch", "kick", "youtube", "tiktok"]


def test_a_long_timed_message_is_whole_in_its_tip(window):
    """(Dew, build 18, F4; Petal) each was cut at the row's end, with no way to read it all."""
    long = "Follow for more sloth streams, and say hi in chat, every one of you is welcome here at any hour " * 2
    window.data["timed"]["items"] = [{"id": "t1", "text": long.strip(), "places": ["twitch"], "enabled": True,
                                       "send_as": "bot", "group": ""}]
    window.fill_timed()
    tip = window.timed_by_id["t1"].text_box.toolTip()
    assert " ".join(tip.split()).startswith(" ".join(long.split()))



def test_empty_commands_and_timed_have_a_green_add(window):
    """(Petal, build 18 B4) an empty page had only the small + at the top."""
    window.data["timed"]["items"] = []
    window.fill_timed()
    assert not window.no_timed_add.isHidden()
    window.no_timed_add.click()
    assert window.no_timed_add.isHidden() and len(window.data["timed"]["items"]) == 1
