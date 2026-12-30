"""The First Five store plugin: five SprigCast-made rewards, claimed in turn, once per viewer per stream."""

import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from sprigcast import community, plugin_store
from sprigcast.core import cards, painted
from sprigcast.core.source import create_source, known_kinds
from sprigcast.events import StreamEvent

pytest.importorskip("PySide6.QtWidgets")

MAY = datetime(2026, 5, 10, 12).timestamp()  # noqa: DTZ001
JUNE = datetime(2026, 6, 1, 9).timestamp()  # noqa: DTZ001


@pytest.fixture
def ff(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "first_five")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_first_five"]
    module.BOARD = module.Board(tmp_path / "ff.json")
    for i, reward in enumerate(module.REWARDS):
        reward.id = f"R{i + 1}"
    module._SETTINGS.clear()
    module._SETTINGS.update(module.FirstFiveSource.defaults)
    calls = []
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: calls.append((job.__name__, args)))
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "me")
    module.calls = calls
    yield module
    module._SETTINGS.clear()
    plugin_store.remove(tmp_path / "plugins", "first_five")
    assert "first_five" not in known_kinds()


def claim(place, user="Fern", uid="1", ref="x"):
    return StreamEvent("redeem", "twitch", user=user, user_id=uid, reward_id=f"R{place}", ref=ref)


def test_going_live_opens_only_first(ff):
    ff.heard(StreamEvent("online", "twitch"), MAY)
    changes = [c[1] for c in ff.calls if c[0] == "change_reward"]
    assert changes[0] == ("R1", "First Five: Claim 1st Place", None, False, True)
    assert all(c[3] is True for c in changes[1:]) and len(changes) == 5
    assert [c[4] for c in changes] == [True, False, False, False, False]  # only 1st shows; the rest wait their turn
    ff.calls.clear()
    ff.heard(StreamEvent("offline", "twitch"), MAY + 9000)
    assert all(c[1][3] is True for c in ff.calls)


def test_the_stream_ending_puts_the_names_back_and_hides_every_place(ff):
    ff.heard(StreamEvent("online", "twitch"), MAY)
    ff.heard(claim(1), MAY + 10)
    ff.heard(claim(2, "Moss", "2", ref="m"), MAY + 20)
    ff.calls.clear()
    ff.heard(StreamEvent("offline", "twitch"), MAY + 9000)
    changes = [c[1] for c in ff.calls if c[0] == "change_reward"]
    assert changes == [(f"R{i}", f"First Five: Claim {p} Place", None, True, False)
                       for i, p in enumerate(ff.PLACES, 1)]  # claim names back, all hidden
    assert [p["name"] for p in ff.BOARD.places] == ["Fern", "Moss"]  # the card and apps still know this stream's


def test_claims_in_turn(ff):
    ff.heard(StreamEvent("online", "twitch"), MAY)
    ff.calls.clear()
    assert ff.heard(claim(1), MAY + 10) == "taken"
    assert ff.calls == [("settle", ("R1", "x", True)), ("change_reward", ("R1", "Fern was 1st", None, True)),
                        ("change_reward", ("R2", "First Five: Claim 2nd Place", None, False, True)),
                        ("send_chat", ("me", "Fern is 1st today! +5 for the month."))]
    ff.calls.clear()
    assert ff.heard(claim(2, ref="y"), MAY + 20) == "you already have a place this stream"
    assert ff.calls[0] == ("settle", ("R2", "y", False))
    assert ff.heard(claim(3, "Moss", "2"), MAY + 30) == "2nd place is next"
    assert ff.heard(claim(2, "Moss", "2"), MAY + 40) == "taken"
    assert ff.BOARD.rows["2"]["points"] == 4 and [p["name"] for p in ff.BOARD.places] == ["Fern", "Moss"]


def test_a_new_stream_starts_fresh_and_the_month_crowns_a_winner(ff):
    ff.heard(StreamEvent("online", "twitch"), MAY)
    ff.heard(claim(1, "Moss", "2"), MAY + 1)
    ff.heard(claim(2, "Fern", "1"), MAY + 2)
    ff.heard(StreamEvent("online", "twitch"), MAY + 86400)
    assert ff.BOARD.places == []
    ff.heard(claim(1, "Fern", "1"), MAY + 86401)
    ff.heard(claim(2, "Moss", "2"), MAY + 86402)  # 9 points each, one 1st each: Moss scored first
    ff.calls.clear()
    ff.heard(StreamEvent("online", "twitch"), JUNE)
    assert ff.calls[0] == ("send_chat", ("me", "Moss won the May 2026 First Five with 9 points and 1 first place!"))
    assert ff.BOARD.rows == {}


def test_card_and_apps(ff, monkeypatch):
    from sprigcast.control.native import ApiError

    clock = [10.0]
    monkeypatch.setattr(ff.time, "monotonic", lambda: clock[0])
    source = create_source("first_five", "f", {})
    assert not source.video_frame()[..., 3].any()
    ff.heard(StreamEvent("online", "twitch"), MAY)
    ff.heard(claim(1), MAY + 1)
    ff.heard(claim(2, "Moss", "2"), MAY + 2)
    assert tuple(map(cards.plain, ff.card_words())) == ("Moss is 2nd!", "1st Fern · 2nd Moss")  # (173) marks
    assert source.video_frame()[..., 3].any()
    clock[0] += 16
    assert not source.video_frame()[..., 3].any()
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="first_five", settings={})]))
    with pytest.raises(ApiError):
        ff._get(SimpleNamespace(col=SimpleNamespace(sources=[])), {})
    got = ff._get(api, {})
    assert got["places"] == [{"place": "1st", "name": "Fern"}, {"place": "2nd", "name": "Moss"}]
    assert ff._reset(api, {})["places"] == []


def test_one_to_five_places(ff):
    """User 2026-12-05: "if they just want 1 redeem they can set it up for that"."""
    ff._SETTINGS["places"] = 1
    ff.heard(StreamEvent("online", "twitch"), MAY)
    changes = [c[1] for c in ff.calls if c[0] == "change_reward"]
    assert changes[0] == ("R1", "First Five: Claim 1st Place", None, False, True)
    assert all(c == (f"R{i + 2}", None, None, True, False) for i, c in enumerate(changes[1:]))  # hidden
    ff.calls.clear()
    assert ff.heard(claim(1), MAY + 1) == "taken"
    assert not any(c[1][0] == "R2" for c in ff.calls if c[0] == "change_reward")  # nothing opens after 1st
    assert ff.heard(claim(1, "Moss", "2", "z"), MAY + 2) == "1st place is taken"
    ff._SETTINGS["places"] = 3
    ff.heard(StreamEvent("online", "twitch"), MAY + 86400)
    ff.heard(claim(1, "Moss", "2"), MAY + 86401)
    ff.heard(claim(2, "Fern", "1"), MAY + 86402)
    ff.heard(claim(3, "Pal", "3"), MAY + 86403)
    assert ff.heard(claim(4, "Sky", "4"), MAY + 86404) == "every place is taken"


def test_what_each_viewer_did_is_kept(ff):
    ff.heard(StreamEvent("online", "twitch"), MAY)
    ff.heard(claim(1), MAY + 1)
    ff.heard(StreamEvent("online", "twitch"), MAY + 86400)
    ff.heard(claim(1, "Moss", "2"), MAY + 86401)
    ff.heard(claim(2), MAY + 86402)
    fern = ff.BOARD.leaders()[0]
    assert fern == {"name": "Fern", "points": 9, "firsts": 1, "claims": 2, "taken": [1, 1, 0, 0, 0]}
    again = ff.Board(ff.BOARD.path)  # kept in its file
    assert again.rows["1"]["taken"] == [1, 1, 0, 0, 0] and again.rows["1"]["last"] == MAY + 86402


def test_reset_each_month_and_by_hand(ff):
    ff._SETTINGS["monthly_reset"] = False
    ff.heard(StreamEvent("online", "twitch"), MAY)
    ff.heard(claim(1), MAY + 1)
    ff.calls.clear()
    ff.heard(StreamEvent("online", "twitch"), JUNE)
    assert ff.BOARD.rows["1"]["points"] == 5 and not any(c[0] == "send_chat" for c in ff.calls)  # keeps adding up
    ff.BOARD.reset_month(JUNE + 5)
    assert ff.BOARD.rows == {} and ff.BOARD.month == "2026-06"
    added = []
    ff._menu(None, SimpleNamespace(kind="first_five"), lambda label, job: added.append(label))
    assert added == ["Reset This Month"]
    collection = SimpleNamespace(sources=[SimpleNamespace(kind="first_five")])
    assert ff._hotkeys(collection) == [("first_five:reset_month", "First Five: Reset This Month")]


def test_a_places_two_rewards_share_a_line_and_kick_waits_for_its_sign_in(monkeypatch):
    """(Petal 2026-12-30) one Rewards card, "Twitch" and "Kick" over two boxes of one width; no Kick box without Kick."""
    from PySide6.QtWidgets import QApplication

    from sprigcast.app import settings_parts
    from sprigcast.app.settings_dialog import SettingsDialog
    from sprigcast.output import stream_details
    from sprigcast.store.first_five import FirstFiveSource as cls

    QApplication.instance() or QApplication([])
    signed_in = {"twitch", "kick"}
    monkeypatch.setattr(stream_details, "account", lambda platform, *_: platform if platform in signed_in else "")
    long = "A Reward With a Name Far Too Long for Its Box"
    d = SettingsDialog("First Five", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    try:
        twitch, kick = d.fields["reward_id_1"], d.fields["kick_reward_id_1"]
        row = settings_parts.row_of(twitch)
        assert row is settings_parts.row_of(kick) is d.rows["reward_id_1"]
        twitch.addItem(long, "r1")
        twitch.setCurrentIndex(twitch.count() - 1)
        d.show()
        QApplication.processEvents()
        assert twitch.width() == kick.width() and twitch.toolTip() == long
        assert twitch.accessibleName() != kick.accessibleName()
        assert d.values()["reward_id_1"] == "r1"
    finally:
        d.close()
    signed_in.discard("kick")
    d = SettingsDialog("First Five", dict(cls.defaults), dict(cls.defaults), None, cls=cls)
    try:
        assert "reward_id_1" in d.fields and "kick_reward_id_1" not in d.fields
    finally:
        d.close()
