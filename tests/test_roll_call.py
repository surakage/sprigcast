"""The Roll Call store plugin: one check-in a day with a SprigCast-made reward, a monthly leaderboard."""

import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from sprigcast import community, plugin_store
from sprigcast.core import cards, painted
from sprigcast.core.source import create_source, known_kinds
from sprigcast.events import StreamEvent

pytest.importorskip("PySide6.QtWidgets")

DAY1 = datetime(2026, 5, 10, 12).timestamp()
DAY2 = datetime(2026, 5, 11, 12).timestamp()
JUNE = datetime(2026, 6, 1, 9).timestamp()


@pytest.fixture
def rc(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "roll_call")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_roll_call"]
    module.BOOK = module.Book(tmp_path / "rc.json")
    module.REWARD.id = "R"
    module._SETTINGS.clear()
    module._SETTINGS.update(module.RollCallSource.defaults)
    calls = []
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: calls.append((job.__name__, args)))
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "me")
    module.calls = calls
    yield module
    module._SETTINGS.clear()
    plugin_store.remove(tmp_path / "plugins", "roll_call")
    assert "roll_call" not in known_kinds()


def checkin(user="Fern", uid="1", ref="x"):
    return StreamEvent("redeem", "twitch", user=user, user_id=uid, reward_id="R", ref=ref)


def test_once_a_day(rc):
    assert rc.heard(checkin(), DAY1) == "in"
    assert rc.calls[0] == ("settle", ("R", "x", True))
    assert rc.calls[1] == ("send_chat", ("me", "Fern checked in! You have 1 check-in for May 2026 and rank #1."))
    rc.calls.clear()
    assert rc.heard(checkin(ref="y"), DAY1 + 600) == "already"
    assert rc.calls == [("settle", ("R", "y", False)),
                        ("send_chat", ("me", "Fern, you already checked in today. Your points are back."))]
    assert rc.heard(checkin(ref="z"), DAY2) == "in" and rc.BOOK.rows["1"]["count"] == 2


def test_the_month_winner_ties_go_to_the_first(rc):
    rc.heard(checkin("Moss", "2"), DAY1)
    rc.heard(checkin("Fern", "1"), DAY1 + 60)
    rc.heard(checkin("Fern", "1"), DAY2)
    rc.heard(checkin("Moss", "2"), DAY2)
    assert rc.BOOK.rank("2") == 1  # 2 each: Moss checked in first
    rc.calls.clear()
    rc.heard(StreamEvent("online", "twitch"), JUNE)
    assert rc.calls == [("send_chat", ("me", "Moss won the May 2026 Roll Call with 2 check-ins!"))]
    assert rc.BOOK.rows == {} and rc.BOOK.month == "2026-06"


def test_other_rewards_are_left_alone(rc):
    assert rc.heard(StreamEvent("redeem", "twitch", user="A", user_id="1", reward_id="other"), DAY1) is None
    assert rc.calls == []


def test_kept_between_runs(rc, tmp_path):
    rc.heard(checkin(), DAY1)
    again = rc.Book(tmp_path / "rc.json")
    assert again.rows["1"]["count"] == 1 and again.month == "2026-05"


def test_card_after_a_check_in(rc, monkeypatch):
    clock = [10.0]
    monkeypatch.setattr(rc.time, "monotonic", lambda: clock[0])
    source = create_source("roll_call", "r", {})
    assert not source.video_frame()[..., 3].any()
    rc.heard(checkin("Moss", "2"), DAY1)
    rc.heard(checkin("Fern", "1"), DAY1)
    assert tuple(map(cards.plain, rc.card_words(rc._SETTINGS))) == ("Fern checked in!", "1. Moss 1 · 2. Fern 1")  # (173)
    assert source.video_frame()[..., 3].any()
    clock[0] += 21
    assert not source.video_frame()[..., 3].any()


def test_chat_message_only_never_shows_the_card(rc, monkeypatch):
    """(user 2026-12-13) a reward plugin can only send its chat message when there's no room for its card."""
    from sprigcast.core import showing

    monkeypatch.setattr(showing, "EDITING", True)  # not even in Build
    monkeypatch.setattr(showing, "SAMPLES", {"r"})  # its Show Sample on too
    source = create_source("roll_call", "r", {"on_screen": showing.CHAT})
    rc.heard(checkin("Fern", "1"), DAY1)
    assert not source.video_frame()[..., 3].any()
    assert ("chat", "Chat Message Only") in rc.RollCallSource.choices["on_screen"]


def test_apps(rc):
    from sprigcast.control.native import ApiError

    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="roll_call", settings={})]))
    with pytest.raises(ApiError):
        rc._get(SimpleNamespace(col=SimpleNamespace(sources=[])), {})
    rc.heard(checkin(), DAY1)
    assert rc._get(api, {})["leaders"] == [{"name": "Fern", "count": 1}]
    assert rc._reset_month(api, {})["leaders"] == []


def test_reset_each_month_off_and_by_hand(rc):
    rc._SETTINGS["monthly_reset"] = False
    rc.heard(checkin("Moss", "2"), DAY1)
    rc.calls.clear()
    rc.heard(StreamEvent("online", "twitch"), JUNE)
    assert rc.calls == [] and rc.BOOK.rows["2"]["count"] == 1  # the counts keep adding up
    added = []
    rc._menu(None, SimpleNamespace(kind="roll_call"), lambda label, job: added.append((label, job)))
    assert [a[0] for a in added] == ["Reset This Month"]
    added[0][1]()
    assert rc.BOOK.rows == {}
    collection = SimpleNamespace(sources=[SimpleNamespace(kind="roll_call")])
    assert rc._hotkeys(collection) == [("roll_call:reset_month", "Roll Call: Reset This Month")]


def test_the_leaderboard_in_its_settings(rc):
    """(user 2026-12-27 "roll call track how many times they check in track with a leaderboard, and have the option
    to reset a month or not") most check-ins first, with the last day; Reset Each Month sits in the Leaderboard step."""
    from datetime import datetime

    board = rc.RollCallSource.leaderboard
    assert board.step == "Leaderboard" and board.files == ("roll_call.json",)
    assert any(t == "Leaderboard" and "monthly_reset" in keys for t, keys in rc.RollCallSource.steps)
    day = datetime(2026, 12, 27, 12).timestamp()
    rc.BOOK.check_in("1", "Ash", day)
    rc.BOOK.check_in("2", "Birch", day)
    rc.BOOK.check_in("2", "Birch", day + 86_400)
    assert [r[:2] for r in rc.board_rows()[:2]] == [("Birch", "2"), ("Ash", "1")]
    from datetime import date
    today = date(2026, 12, 28)
    assert [rc._day_words(d, today) for d in ("2026-12-28", "2026-12-27", "2026-12-24")] == \
        ["Today", "Yesterday", "Dec 24"]
    board.reset_now()
    assert rc.board_rows() == []
