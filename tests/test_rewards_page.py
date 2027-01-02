"""Viewers › Rewards in the Chat window (app/view_rewards.py): Twitch/Kick cards by folder, the Points Shop and
the Queues tab."""

import pytest

from sprigcast import community, rewards, viewer_requests as vr


@pytest.fixture
def page(monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    data = {**vr.DEFAULTS, "enabled": True, "waiting": [], "next": 1, "shop": []}
    monkeypatch.setattr(vr, "load", lambda: data)
    monkeypatch.setattr(vr, "save", lambda: None)
    monkeypatch.setattr(vr, "_points", lambda place="twitch": (True, "Leaves"))
    monkeypatch.setattr(community, "_account", lambda: "someone")
    found = [rewards.Reward("twitch", "1", "Hydrate!", 500, ours=True),
             rewards.Reward("twitch", "2", "Other App's", 300)]
    monkeypatch.setattr(rewards, "list_rewards", lambda place: list(found))
    saved = []

    def save(r, others=None):
        saved.append(r)
        return r

    monkeypatch.setattr(rewards, "save", save)
    monkeypatch.setattr(community, "session_redeems", lambda place, rid: [])

    def sync(job, done=None):
        try:
            result, error = job(), None
        except Exception as exc:  # noqa: BLE001
            result, error = None, exc
        if done is not None:
            done(result, error)

    from sprigcast.app.view_rewards import RewardsPage

    made = RewardsPage(sync, lambda: None)
    made.data, made.saved = data, saved
    yield made
    made.deleteLater()


def test_twitch_cards_ours_switch_others_locked(page):
    from sprigcast.app.view_rewards import TileCard

    page.tabs.set_value("twitch")
    page._picked("twitch")
    tab = page.places["twitch"]
    tab.load()
    cards = tab.findChildren(TileCard)
    assert len(cards) == 2
    assert sum(hasattr(c, "switch") for c in cards) == 1  # another app's reward has a lock, no switch
    mine = next(c for c in cards if hasattr(c, "switch"))
    mine.switch.setChecked(False)
    assert page.saved and page.saved[-1].enabled is False


def test_find_narrows_the_cards(page):
    from sprigcast.app.view_rewards import TileCard

    tab = page.places["twitch"]
    tab.load()
    page.find_text.setText("hydr")
    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # the cards cleared away
    assert len(tab.findChildren(TileCard)) == 1


def test_shop_waiting_card_hides_when_empty_and_counts(page):
    page.shop.refresh()
    assert page.shop.wait.isHidden()
    page.data["waiting"] = [{"n": 1, "kind": "request", "key": "twitch:1", "name": "a", "what": "Song", "cost": 10}]
    counts = []
    page.waiting.connect(counts.append)
    page.shop.refresh()
    assert not page.shop.wait.isHidden()
    assert counts[-1] == 1


def test_shop_items_add_and_delete(page):
    page.shop._keep(None, dict(vr.ITEM_DEFAULTS, name="Sing a Song", cost=100))
    assert [i["name"] for i in page.data["shop"]] == ["Sing a Song"]
    page.shop._keep(page.data["shop"][0], None)
    assert page.data["shop"] == []


def test_tabs_show_their_own_head_and_foot(page):
    page.show()
    page._picked("shop")
    assert page.shop_on.isVisible() and not page.add.isVisible()
    assert all(w.property("tabHidden") for w in page.place_foot)
    page._picked("queues")
    assert page.pause.isVisible() and not page.shop_on.isVisible()
    from PySide6.QtCore import QSettings

    QSettings().setValue(rewards.KICK_REWARDS, True)  # (Kick rewards off: no list, so no tools either)
    page._picked("kick")
    assert page.add.isVisible() and not page.pause.isVisible()
    QSettings().remove(rewards.KICK_REWARDS)


def test_signed_out_shows_no_tools_for_a_list_it_hasnt(page, monkeypatch):
    """(Petal, 01-02: row 17 inside Chat as in Tools > Rewards) signed out of Twitch: + Add, Find, New Folder and
    Refresh hide; signed in again, they're back."""
    page.show()
    page._picked("twitch")
    assert page.add.isVisible() and page.find_text.isVisible()
    monkeypatch.setattr(community, "_account", lambda: "")
    page.places["twitch"].fill()
    assert not page.add.isVisible() and not page.find_text.isVisible()
    assert all(w.property("tabHidden") for w in page.place_foot)
    monkeypatch.setattr(community, "_account", lambda: "someone")
    page.places["twitch"].fill()
    assert page.add.isVisible() and not any(w.property("tabHidden") for w in page.place_foot)
