"""Chat, Rewards and Sprouts list only the platforms you're signed in to (user 2026-12-30), as plugin settings do."""

import pytest

pytest.importorskip("PySide6.QtWidgets")

from sprigcast.app import shown_places  # noqa: E402


@pytest.fixture
def mine(app, monkeypatch):
    """mine("kick") signs in to Kick alone; names: channels whose chat is read by name."""
    from sprigcast.app import chat_panel
    from sprigcast.chat import tikfinity

    def sign_in(*places, names=()):
        monkeypatch.setattr(shown_places, "signed_in", lambda: set(places))
        monkeypatch.setattr(chat_panel, "saved_names", lambda: {n: "someone" for n in names})
        monkeypatch.setattr(tikfinity, "enabled", lambda: "tiktok" in places)

    monkeypatch.setattr(tikfinity, "SUPPORTED", True)
    return sign_in


@pytest.fixture(scope="module")
def app():
    from PySide6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


def shown(widgets):
    return {place for place, widget in widgets.items() if not widget.isHidden()}


def test_a_command_shows_your_places_and_keeps_the_hidden_ones_as_they_were(mine):
    from sprigcast.app.chat_bot_window import PlaceChips

    mine("kick")
    chips = PlaceChips(["twitch", "kick"])
    assert shown(chips.chips) == {"kick"}
    assert chips.places() == ["twitch", "kick"]  # Twitch comes back on with its sign-in
    chips.chips["kick"].click()
    assert chips.places() == ["twitch"]
    assert PlaceChips().places() == ["kick"]  # something new never starts on a place that isn't shown
    mine("twitch", "kick")
    assert shown(PlaceChips().chips) == {"twitch", "kick"} and PlaceChips().places() == ["twitch"]
    mine()  # signed in nowhere: all of them, so it can be set up first
    assert {"twitch", "kick", "youtube"} <= shown(PlaceChips().chips)


def test_a_chat_read_by_name_alone_shows_too(mine):
    mine("kick", names=["youtube"])
    assert shown_places.chat_hidden() == {"twitch", "tiktok"}
    assert shown_places.hidden() == {"twitch", "youtube", "tiktok"}  # (no rewards there without a sign-in)


def test_rewards_opens_on_a_place_of_yours(mine, monkeypatch):
    from PySide6.QtCore import QSettings

    from sprigcast.app import view_rewards

    monkeypatch.setattr(view_rewards.PlatformTab, "load", lambda self, *a, **k: None)
    QSettings().setValue(view_rewards.SUB, "twitch")
    for places, tabs, first in ((("kick",), {"kick", "shop", "queues"}, "kick"),
                                (("youtube",), {"shop", "queues"}, "shop"),
                                (("twitch", "kick"), {"twitch", "kick", "shop", "queues"}, None)):
        mine(*places)
        page = view_rewards.RewardsPage(lambda *a, **k: None, None)
        assert shown(page.tabs.buttons) == tabs
        assert first is None or page.tabs.value() == first
        page.deleteLater()


def test_activity_shows_your_places_and_any_that_sent_something(mine):
    from sprigcast.app import activity_panel

    mine("twitch")
    panel = activity_panel.ActivityPanel()

    def pills():
        return shown({b.property("platform"): b for b in panel.pills.buttons()})

    assert pills() == {"", "twitch"}
    mine("twitch", "youtube")
    panel._show_mine()
    assert pills() == {"", "twitch", "youtube"}
    panel.show_only("youtube")
    mine("twitch")
    panel._show_mine()
    assert pills() == {"", "twitch"} and panel.only == ""
    panel.events.append(activity_panel.Event("kick", "Moss", "Followed", 0.0))
    panel._show_mine()
    assert pills() == {"", "twitch", "kick"}


def test_a_sprouts_when_leaves_out_platforms_you_are_not_on(mine):
    from types import SimpleNamespace

    from sprigcast.app import sprout_boxes, sprout_picker

    ctx = SimpleNamespace(sign_in=lambda: None)
    mine("kick")
    tiles = sprout_picker.when_tiles(ctx)
    kinds = {t.row["kind"] for ts in tiles.values() for t in ts}
    assert "Twitch" not in tiles and "TikTok" not in tiles
    assert "reward" in kinds and not {"gift", "hype"} & kinds  # (Kick has rewards)
    assert sprout_boxes._mine([("twitch", "Twitch"), ("kick", "Kick")], "twitch") == [("twitch", "Twitch"), ("kick", "Kick")]
    assert sprout_boxes._mine([("twitch", "Twitch"), ("kick", "Kick")], "kick") == [("kick", "Kick")]
    assert sprout_boxes._mine([("on", "On"), ("off", "Off")], "on") == [("on", "On"), ("off", "Off")]
    mine("twitch", "tiktok")
    assert {"Twitch", "TikTok"} <= set(sprout_picker.when_tiles(ctx))


def test_simulate_lists_the_events_of_your_places(mine):
    from sprigcast.app import source_preview

    sims = [("follow", "Follow", "twitch"), ("gift", "Gift", "tiktok"), ("raid", "Raid", "kick")]

    def listed(sims):
        button = source_preview.simulate_button(sims, lambda _id: None)
        return [a.text() for a in button.sim_menu.actions() if a.text() in ("Follow", "Gift", "Raid")]

    mine("kick")
    assert listed(sims) == ["Raid"]
    assert listed(sims[:1]) == ["Follow"]  # a plugin for another platform alone keeps its own
    mine()
    assert listed(sims) == ["Follow", "Gift", "Raid"]


def test_something_new_answers_on_a_place_you_are_on(mine):
    from sprigcast.app import shown_places

    mine("kick")
    assert shown_places.with_mine(["twitch"]) == ["twitch", "kick"]  # kept, and one that shows
    assert shown_places.with_mine(["kick", "tiktok"]) == ["kick", "tiktok"]
    mine("twitch", "kick")
    assert shown_places.with_mine(["twitch"]) == ["twitch"]
    mine()
    assert shown_places.with_mine(["twitch"]) == ["twitch"]


def test_twitchs_quick_modes_show_with_twitch(mine):
    from sprigcast.app import moderation_pages

    mine("kick")
    assert moderation_pages.HomePage(run=lambda *a, **k: None).quick_card.isHidden()
    mine("twitch")
    assert not moderation_pages.HomePage(run=lambda *a, **k: None).quick_card.isHidden()
