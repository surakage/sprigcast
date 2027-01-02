"""Tools → Rewards (V1): the list, the editor, another app's rewards read only, live checks, Save and Kick's switch."""

import pytest

from sprigcast import rewards

R = rewards.Reward


@pytest.fixture
def window(monkeypatch, tmp_path):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication, QScrollArea

    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastRewardsTest")
    QSettings().clear()
    found = {"twitch": [R("twitch", "1", "Hydrate!", 500, ours=True), R("twitch", "9", "Highlight", 300, ours=False)],
             "kick": [R("kick", "k1", "Sip", 50, ours=True)]}
    saved = []
    monkeypatch.setattr(rewards, "list_rewards", lambda place: list(found[place]))
    from sprigcast import community

    account = ["suraruisuh"]
    monkeypatch.setattr(community, "_account", lambda: account[0])

    def save(r, others=None):
        saved.append(r)
        made = R(**{**r.to_dict(), "id": r.id or "new1", "ours": True})
        found[r.platform] = [x for x in found[r.platform] if x.id != made.id] + [made]  # what the platform has now
        return made

    monkeypatch.setattr(rewards, "save", save)

    def run(job, back):
        try:
            back(job(), None)
        except Exception as exc:  # noqa: BLE001
            back(None, exc)

    from sprigcast.app import rewards_window
    from sprigcast.app.rewards_window import RewardsWindow

    monkeypatch.setattr(rewards_window, "fetch_icon", lambda *a: None)  # no web in tests

    made = RewardsWindow(None, run=run)
    made.saved = saved
    made.found = found
    made.account = account
    return made


def test_lists_ours_and_another_apps(window):
    assert [row.reward.title for row in window.rows] == ["Hydrate!", "Highlight"]
    assert window.picked.title == "Hydrate!" and window.fields.isEnabled()
    window.pick(window.rows[1].reward)
    assert not window.fields.isEnabled() and window.save_button.isHidden() and not window.owner.isHidden()


def test_live_check_and_viewer_card(window):
    window.name.setText("Highlight")  # Twitch already has one by that name
    assert "already has a reward" in window.problem.text() and not window.save_button.isEnabled()
    window.name.setText("Big Sip")
    assert window.problem.isHidden() and window.save_button.isEnabled()
    assert window.viewer.title.text() == "Big Sip"


def test_new_reward_saves(window):
    window.new_reward()
    window.name.setText("Pick a Song")
    window.cost.setValue(800)
    window._save()
    assert window.saved[-1].title == "Pick a Song" and window.saved[-1].cost == 800 and not window.saved[-1].id
    assert any(row.reward.id == "new1" for row in window.rows)


def test_kick_asks_to_turn_rewards_on(window):
    window.show_place("kick")
    assert not window.kick_off.isHidden() and window.main.isHidden()
    window.kick_switch.setChecked(True)
    assert window.kick_off.isHidden() and not window.main.isHidden()
    assert window.limits.isHidden()  # limits are Twitch only


def test_twitch_icon_or_default():
    from sprigcast.app.rewards_window import TWITCH_DEFAULT_ICON, icon_url

    assert icon_url(R("twitch", "1", "A", image="https://x/own.png")) == "https://x/own.png"
    assert icon_url(R("twitch", "2", "B")) == TWITCH_DEFAULT_ICON
    assert icon_url(R("kick", "3", "C")) == ""


def test_boxes_type_clear_and_enter_saves(window):
    """(user 2026-12-06 "make sure the inputs dont have the input bug") Every number box clears with Delete from any
    pick of its text and is typed over (no hidden character, no thousands comma); the name keeps its caret; Enter
    in a box saves and the window stays open."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window.show()
    boxes = [window.cost, *(number for _switch, number in window.limit_boxes.values())]
    for switch, _number in window.limit_boxes.values():
        switch.setChecked(True)
    for box in boxes:
        line = box.lineEdit()
        assert box.prefix() == "" and not box.isGroupSeparatorShown()
        for start in range(3):
            box.setValue(250)
            line.setSelection(start, len(line.text()) - start)
            QTest.keyClick(line, Qt.Key.Key_Delete)
            assert line.text() == "250"[:start]
        box.setValue(250)
        line.selectAll()
        QTest.keyClicks(line, "1200")
        assert line.text() == "1200"
    window.cost.setValue(5000)
    assert window.cost.lineEdit().text() == "5000"  # never "5,000"
    window.name.setText("Hydrate")
    window.name.setCursorPosition(3)
    QTest.keyClicks(window.name, "X")
    assert window.name.text() == "HydXrate" and window.name.cursorPosition() == 4
    window.prompt.setPlainText("a" * 199)
    cursor = window.prompt.textCursor()
    cursor.setPosition(50)
    window.prompt.setTextCursor(cursor)
    QTest.keyClicks(window.prompt, "bc")  # past 200: the extra "c" is dropped, the caret stays where typing was
    assert window.prompt.toPlainText() == "a" * 50 + "b" + "a" * 149 and window.prompt.textCursor().position() == 51
    before = len(window.saved)
    window.cost.setFocus()
    QTest.keyClick(window.cost.lineEdit(), Qt.Key.Key_Return)
    assert len(window.saved) == before + 1 and window.isVisible()
    window.name.setFocus()
    QTest.keyClick(window.name, Qt.Key.Key_Return)
    assert len(window.saved) == before + 2 and window.isVisible()


def test_reward_color_is_solid():
    """Twitch reward colours can't be see-through: the picker shows no Opacity and the code has no alpha."""
    from PySide6.QtWidgets import QApplication, QScrollArea

    QApplication.instance() or QApplication([])
    from sprigcast.app.color_picker import ColorPicker

    picker = ColorPicker("#9147ff80", None, "Color", alpha=False)
    assert picker.opacity_bar.parent() is None or picker.opacity_bar.isHidden()
    assert picker.text() == "#9147ff"


def test_folders_hold_ours_and_other_apps_have_their_own(window):
    """(user 2026-12-06) make folders, put rewards in them, other apps' rewards in their own folder, shut a folder,
    everything A-Z."""
    from sprigcast.app import reward_folders

    window.found["twitch"] += [R("twitch", "2", "apple toss", 50, ours=True), R("twitch", "8", "Ad Break", 10)]
    window.load("twitch")
    assert [row.reward.title for row in window.rows] == ["apple toss", "Hydrate!", "Ad Break", "Highlight"]
    assert [f.name for f in window.folder_rows] == [reward_folders.OTHER] and not window.folder_rows[0].own
    name = window.new_folder()
    window.move_reward_id("1", name)
    assert [f.name for f in window.folder_rows] == ["New Folder", reward_folders.OTHER]
    assert [(row.reward.title, row.indent) for row in window.rows][:2] == [("Hydrate!", True), ("apple toss", False)]
    window.rename_folder(name, "Drinks")
    window._toggle_folder("Drinks")  # shut: its rewards hide
    assert "Hydrate!" not in [row.reward.title for row in window.rows]
    again = reward_folders.Folders("twitch")  # kept for next time
    assert again.folders == {"Drinks": ["1"]} and again.shut == {"Drinks"}
    window.delete_folder("Drinks")
    assert [row.reward.title for row in window.rows][:2] == ["apple toss", "Hydrate!"]


def test_list_reads_again_when_back_and_keeps_typing(window, monkeypatch):
    """(user 2026-12-06) a name freed or changed on Twitch counts once you come back to the window."""
    from sprigcast.app import rewards_window

    window.name.setText("Highlight")
    assert "already has a reward" in window.problem.text()
    window.found["twitch"] = [r for r in window.found["twitch"] if r.title != "Highlight"]  # deleted on Twitch
    monkeypatch.setattr(rewards_window.time, "monotonic", lambda: 1e9)
    window.load("twitch", quiet=True)
    assert window.name.text() == "Highlight" and window.problem.isHidden()  # the form kept, the check is fresh


def test_save_keeps_the_list_where_it_was(window):
    """(user 2026-12-06) "when i hit save ... it scrolls the reward list to the bottom"."""
    from PySide6.QtWidgets import QApplication, QScrollArea

    window.found["twitch"] = [R("twitch", str(n), f"Reward {n:02}", 100 + n, ours=True) for n in range(30)]
    window.resize(1100, 700)
    window.show()
    window.load("twitch")
    for _ in range(5):
        QApplication.processEvents()
    window.pick(window.rows[8].reward)
    window.rows[8].setFocus()  # clicked: the row has focus, as on the PC
    area = window.rows[0]
    while not isinstance(area, QScrollArea):
        area = area.parentWidget()
    bar = area.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum() // 4)
    QApplication.processEvents()
    before = bar.value()
    window.cost.setValue(999)
    window._save()
    for _ in range(3):
        QApplication.processEvents()
    assert bar.value() == before and window.picked.id == "8"
    window.close()


def test_no_rewards_keeps_three_cards_side_by_side(window):
    """(Lichen, 0.6 test build 2) with no rewards the editor card hid and the other two floated apart: the editor
    stays, as tall as with a reward, with a line on what to do."""
    window.show()
    tall = window.form_frame.sizeHint().height()
    window.found["twitch"] = []
    window.load("twitch")
    from PySide6.QtWidgets import QApplication

    QApplication.processEvents()
    assert window.form_frame.isVisible() and window.form_none.isVisible() and not window.fields.isVisible()
    assert "first reward" in window.form_none.text()
    assert not window.delete_button.isVisible() and not window.save_button.isVisible()
    assert window.form_frame.sizeHint().height() >= tall
    window.close()


def test_show_in_picks_blooms_and_saves_at_once(window, monkeypatch, tmp_path):
    """(user 2026-12-12) Show In: tick the blooms a reward is on in; Every Bloom clears them."""
    from sprigcast import reward_blooms

    monkeypatch.setattr(reward_blooms, "_file", lambda: tmp_path / "reward-blooms.json")
    monkeypatch.setattr(reward_blooms, "_PICKS", None)
    monkeypatch.setattr(window, "_bloom_names", lambda: ["Starting Soon", "Live Gameplay"])
    window.pick(window.rows[0].reward)
    assert window.blooms_button.isEnabled() and window.blooms_button.text() == "Every Bloom"
    window._fill_blooms_menu()
    texts = [a.text() for a in window.blooms_menu.actions() if not a.isSeparator()]
    assert texts == ["Every Bloom", "Starting Soon", "Live Gameplay"]
    gameplay = window.blooms_menu.actions()[-1]
    gameplay.trigger()
    assert reward_blooms.blooms_of("twitch", "1") == ["Live Gameplay"]
    assert window.blooms_button.text() == "Live Gameplay" and "hidden in the rest" in window.blooms_note.text()
    window.blooms_menu.actions()[0].trigger()  # Every Bloom
    assert reward_blooms.blooms_of("twitch", "1") == [] and window.blooms_button.text() == "Every Bloom"
    window.pick(window.rows[1].reward)  # another app's reward: can't be changed
    assert not window.blooms_button.isEnabled()


def test_rewards_follow_the_signed_in_twitch_account(window):
    """(user 2026-12-16) rewards belong to the Twitch account that made them: signed out, none and a sign-in line;
    another account, only its own; back again, the first account's as they were."""
    assert window.twitch_out.isHidden() and [row.reward.title for row in window.rows] == ["Hydrate!", "Highlight"]
    window.account[0] = ""
    window.show_place("twitch")
    assert not window.twitch_out.isHidden() and window.main.isHidden() and window.add.isHidden()
    assert not window.sign_in.isHidden()  # (Petal, build 18 B4) a button, not a path in words
    mine = window.found["twitch"]
    window.found["twitch"] = [R("twitch", "b1", "Stretch", 100, ours=True)]
    window.account[0] = "otherone"
    window.show_place("twitch")
    assert window.twitch_out.isHidden() and [row.reward.title for row in window.rows] == ["Stretch"]
    window.found["twitch"] = mine
    window.account[0] = "suraruisuh"
    window.show_place("twitch")
    assert [row.reward.title for row in window.rows] == ["Hydrate!", "Highlight"]


def test_find_a_reward_shows_only_the_ones_with_the_words(window):
    window.find.setText("hydr")
    shown = [row.reward.title for row in window.rows if not row.isHidden()]
    assert shown == ["Hydrate!"]
    window.find.setText("nothing like it")
    assert all(row.isHidden() for row in window.rows) and window.empty.text() == "No reward has those words."
    window.find.setText("")
    assert not any(row.isHidden() for row in window.rows) and window.empty.isHidden()


def test_this_session_lists_this_streams_redemptions_newest_first(window):
    import time
    from types import SimpleNamespace as NS

    from sprigcast import community, plugin_hooks

    reward = window.rows[0].reward
    assert community.session_redeems("twitch", reward.id) == []  # offline: nothing kept
    plugin_hooks.output_changed("stream", time.monotonic() - 600)
    try:
        for who, ago in (("fern", 300), ("moss", 60)):
            community._keep_redeem(NS(platform="twitch", reward_id=reward.id, user=who, at=time.monotonic() - ago))
        community._keep_redeem(NS(platform="twitch", reward_id=reward.id, user="tester", at=time.monotonic(), test=True))
        assert [r["user"] for r in community.session_redeems("twitch", reward.id)] == ["moss", "fern"]
        window.pick(reward)
        assert window.session.count.text() == "2 Redeemed"
        assert window.session.lines[0][0].text() == "moss" and window.session.lines[0][1].text() == "1 min ago"
        plugin_hooks.output_changed("stream", None)
        plugin_hooks.output_changed("stream", time.monotonic())  # the next stream starts empty
        assert community.session_redeems("twitch", reward.id) == []
    finally:
        plugin_hooks.output_changed("stream", None)


def test_small_screens_fold_what_viewers_see_behind_the_eye(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from sprigcast.app import rewards_window

    monkeypatch.setattr(rewards_window, "_widths", lambda _parent: rewards_window.FOLDED_W)
    monkeypatch.setattr(rewards, "list_rewards", lambda place: [R("twitch", "1", "Hydrate!", 500, ours=True)])
    from sprigcast import community

    monkeypatch.setattr(community, "_account", lambda: "suraruisuh")
    monkeypatch.setattr(rewards_window, "fetch_icon", lambda *a: None)
    w = rewards_window.RewardsWindow(None, run=lambda job, back: back(job(), None))
    assert w.folded and w.eye is not None and w.viewer_frame.parent() is w.viewer_pop
    w.show_viewer_card()
    assert w.viewer_pop.isVisible() and w.viewer.title.text() == "Hydrate!"
    w.show_viewer_card()
    assert not w.viewer_pop.isVisible()
