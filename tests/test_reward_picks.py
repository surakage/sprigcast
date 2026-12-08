"""(user 2026-12-08) Plugins never make their own channel point rewards: their pop-ups show a drop-down of the rewards
made in Tools > Rewards (`reward_picks`); an older setup shows the reward the plugin made before as picked."""

import pytest

from sprigcast import community

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def dialog_for(monkeypatch):
    from PySide6.QtCore import QCoreApplication, QSettings
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    QCoreApplication.setOrganizationName("SprigCastRewardPicksTest")
    QSettings().clear()
    monkeypatch.setattr(community, "reward_choices",
                        lambda platform="twitch": [("", "None"), ("A", "Check In"), ("B", "Crown")])
    made = []

    def make(kind, settings):
        from sprigcast.app.settings_dialog import SettingsDialog
        from sprigcast.core.source import source_class

        cls = source_class(kind)
        d = SettingsDialog(cls.label, dict(cls.defaults), {**cls.defaults, **settings}, None, cls=cls)
        made.append(d)
        return d

    yield make
    for d in made:
        d.deleteLater()


def test_a_picked_reward_shows_and_saves(dialog_for):
    import sprigcast.store.roll_call  # noqa: F401 (registers its kind)

    d = dialog_for("roll_call", {"reward_id": "B"})
    box = d.fields["reward_id"]
    assert [box.itemText(i) for i in range(box.count())] == ["None", "Check In", "Crown"]
    assert box.currentData() == "B"
    box.setCurrentIndex(0)
    assert d.values()["reward_id"] == ""  # none picked: the plugin uses no reward


def test_never_set_shows_the_one_made_before(dialog_for, monkeypatch):
    from sprigcast.store import fan_crown

    monkeypatch.setattr(fan_crown.REWARD, "id", "")
    monkeypatch.setattr(fan_crown.REWARD, "_old", "A")
    d = dialog_for("fan_crown", {})
    assert d.fields["reward_id"].currentData() == "A"
    from sprigcast.core.source import source_class

    assert "reward_id" not in source_class("fan_crown").defaults  # kept out: only a pick here saves one


def test_a_reward_not_listed_stays_picked(dialog_for):
    import sprigcast.store.roll_call  # noqa: F401

    d = dialog_for("roll_call", {"reward_id": "ZZ"})
    box = d.fields["reward_id"]
    assert box.currentData() == "ZZ" and box.currentText() == "A Reward Not Listed"


def test_first_five_shows_a_reward_per_place_used(dialog_for):
    import sprigcast.store.first_five  # noqa: F401

    d = dialog_for("first_five", {"places": 2})
    d.show()
    assert all(f"reward_id_{n}" in d.fields for n in range(1, 6))
    assert d.rows["reward_id_2"].isVisibleTo(d) and not d.rows["reward_id_3"].isVisibleTo(d)
