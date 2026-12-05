"""The First Five store plugin: five SprigCast-made rewards, claimed in turn, once per viewer per stream."""

import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from sprigcast import community, plugin_store
from sprigcast.core import painted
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
    assert changes[0] == ("R1", "First Five: Claim 1st Place", None, False)
    assert all(c[3] is True for c in changes[1:]) and len(changes) == 5
    ff.calls.clear()
    ff.heard(StreamEvent("offline", "twitch"), MAY + 9000)
    assert all(c[1][3] is True for c in ff.calls)


def test_claims_in_turn(ff):
    ff.heard(StreamEvent("online", "twitch"), MAY)
    ff.calls.clear()
    assert ff.heard(claim(1), MAY + 10) == "taken"
    assert ff.calls == [("settle", ("R1", "x", True)), ("change_reward", ("R1", "Fern was 1st", None, True)),
                        ("change_reward", ("R2", "First Five: Claim 2nd Place", None, False)),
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
    assert ff.card_words() == ("Moss is 2nd!", "1st Fern · 2nd Moss")
    assert source.video_frame()[..., 3].any()
    clock[0] += 16
    assert not source.video_frame()[..., 3].any()
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="first_five", settings={})]))
    with pytest.raises(ApiError):
        ff._get(SimpleNamespace(col=SimpleNamespace(sources=[])), {})
    got = ff._get(api, {})
    assert got["places"] == [{"place": "1st", "name": "Fern"}, {"place": "2nd", "name": "Moss"}]
    assert ff._reset(api, {})["places"] == []
