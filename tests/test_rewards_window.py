"""Tools → Rewards (V1): the list, the editor, another app's rewards read only, live checks, Save and Kick's switch."""

import pytest

from sprigcast import rewards

R = rewards.Reward


@pytest.fixture
def window(monkeypatch, tmp_path):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastRewardsTest")
    QSettings().clear()
    found = {"twitch": [R("twitch", "1", "Hydrate!", 500, ours=True), R("twitch", "9", "Highlight", 300, ours=False)],
             "kick": [R("kick", "k1", "Sip", 50, ours=True)]}
    saved = []
    monkeypatch.setattr(rewards, "list_rewards", lambda place: list(found[place]))

    def save(r, others=None):
        saved.append(r)
        return R(**{**r.to_dict(), "id": r.id or "new1", "ours": True})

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
