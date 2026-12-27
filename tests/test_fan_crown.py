"""The Fan Crown store plugin: viewers take a crown from each other with a SprigCast-made channel point reward."""

import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from sprigcast import plugin_store
from sprigcast.core import painted
from sprigcast.core.source import create_source, known_kinds
from sprigcast.events import StreamEvent

pytest.importorskip("PySide6.QtWidgets")

MAY = datetime(2026, 5, 10, 12).timestamp()
JUNE = datetime(2026, 6, 1, 9).timestamp()


@pytest.fixture
def fc(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    plugin = next(p for p in plugin_store.catalog() if p.id == "fan_crown")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_fan_crown"]
    module.CROWN = module.Crown(tmp_path / "crown.json")
    module.REWARD.id = "R"
    module._SETTINGS.clear()
    module._SETTINGS.update(module.FanCrownSource.defaults)
    calls = []
    from sprigcast import community

    monkeypatch.setattr(community, "twitch_call", lambda job, *args: calls.append((job.__name__, args)))
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "me")
    module.calls = calls
    yield module
    module._SETTINGS.clear()
    plugin_store.remove(tmp_path / "plugins", "fan_crown")
    assert "fan_crown" not in known_kinds()


def claim(user="Fern", uid="1", reward="R", ref="x"):
    return StreamEvent("redeem", "twitch", user=user, user_id=uid, reward_id=reward, ref=ref, amount=500)


def test_prices_go_up_and_stop_at_the_top(fc):
    s = fc.FanCrownSource.defaults
    assert fc.next_cost(500, s) == 750
    assert fc.next_cost(9900, s) == 10000
    assert fc.next_cost(500, {**s, "price_mode": "multiply", "multiply_by": 1.25}) == 625  # Round To 1 (the default)
    assert fc.next_cost(500, {**s, "price_mode": "multiply", "multiply_by": 1.25, "round_to": 50}) == 650  # rounded up
    assert fc.next_cost(500, {**s, "multiply_by": 1.25}) == 750  # Add Points (the default): the multiplier waits
    assert fc.next_cost(500, {**s, "each_capture_adds": 0, "round_to": 1}) == 500


def test_a_claim_takes_the_crown_fulfils_renames_and_tells_chat(fc):
    assert fc.heard(claim(), MAY) == "taken"
    assert fc.CROWN.holder["name"] == "Fern" and fc.CROWN.price(fc._SETTINGS) == 750
    names = [c[0] for c in fc.calls]
    assert names == ["settle", "change_reward", "send_chat"]
    assert fc.calls[0][1] == ("R", "x", True)
    assert fc.calls[1][1] == ("R", "Fern holds the Fan Crown", 750, None)
    assert fc.calls[2][1] == ("me", "Fern took the Fan Crown for 500 points! Next challenge: 750.")
    assert fc.CROWN.board["1"]["points"] == 500


def test_rules_refund_with_the_reason(fc):
    fc.heard(claim(), MAY)
    fc.calls.clear()
    reason = fc.heard(claim(ref="y"), MAY + 60)
    assert "already hold it" in reason
    assert fc.calls[0] == ("settle", ("R", "y", False)) and fc.calls[1][0] == "send_chat"
    assert fc.CROWN.price(fc._SETTINGS) == 750  # nothing changed
    fc._SETTINGS["cooldown"] = 10
    assert fc.heard(claim("Moss", "2"), MAY + 120) == "taken"
    assert fc.heard(claim("Fern", "1"), MAY + 180) == "you can claim it again in 7 min"
    assert fc.heard(claim("Fern", "1"), MAY + 700) == "taken"  # 10 minutes after Fern's last capture
    fc._SETTINGS["you_may_take_it"] = False
    assert fc.heard(claim("Me", "99"), MAY + 9000, own_id="99") == "the streamer can't take it"


def test_other_rewards_and_kinds_are_left_alone(fc):
    assert fc.heard(claim(reward="other"), MAY) is None
    assert fc.heard(StreamEvent("follow", "twitch", user="A"), MAY) is None
    assert fc.calls == []


def test_the_month_turns_and_crowns_a_winner(fc):
    fc.heard(claim("Fern", "1"), MAY)
    fc.heard(claim("Moss", "2"), MAY + 60)
    fc.heard(claim("Fern", "1"), MAY + 3600)  # Fern: 500 + 1000, Moss: 750
    fc.calls.clear()
    assert fc.heard(claim("Ivy", "3"), JUNE) == "taken"
    assert fc.calls[0] == ("send_chat", ("me", "Fern won the May 2026 Fan Crown season with 1,500 points and 2 captures!"))
    assert fc.CROWN.winners[-1]["name"] == "Fern" and fc.CROWN.board.keys() == {"3"}
    assert fc.CROWN.price(fc._SETTINGS) == 750  # started again at the base cost


def test_it_is_kept_between_runs(fc, tmp_path):
    fc.heard(claim(), MAY)
    again = fc.Crown(tmp_path / "crown.json")
    again.load()
    assert again.holder["name"] == "Fern" and again.cost == 750 and again.board["1"]["captures"] == 1


def test_new_crown_each_stream(fc):
    fc.heard(claim(), MAY)
    fc.heard(StreamEvent("online", "twitch"), MAY + 10)
    assert fc.CROWN.holder is not None  # off by default
    fc._SETTINGS["new_each_stream"] = True
    fc.heard(StreamEvent("online", "twitch"), MAY + 20)
    assert fc.CROWN.holder is None and fc.CROWN.board["1"]["points"] == 500


def test_the_card_shows_after_a_capture_then_hides(fc, monkeypatch):
    clock = [50.0]
    monkeypatch.setattr(fc.time, "monotonic", lambda: clock[0])
    source = create_source("fan_crown", "c", {})
    assert not source.video_frame()[..., 3].any()
    fc.heard(claim(), MAY)
    card = source.video_frame()
    assert card is not None and card[..., 3].any()
    clock[0] += 21
    assert not source.video_frame()[..., 3].any()


def test_apps(fc):
    from sprigcast.control.native import ApiError

    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="fan_crown", settings={})]))
    with pytest.raises(ApiError):
        fc._get(SimpleNamespace(col=SimpleNamespace(sources=[])), {})
    fc.heard(claim(), MAY)
    got = fc._get(api, {})
    assert got["holder"] == "Fern" and got["cost"] == 750 and got["next"] == 1000
    assert got["leaders"] == [{"name": "Fern", "points": 500, "captures": 1, "longestMinutes": 0}]
    assert fc._reset(api, {})["holder"] is None
    assert fc._reset_month(api, {})["leaders"] == []


def test_reset_each_month_off_and_by_hand(fc):
    fc._SETTINGS["monthly_reset"] = False
    fc.heard(claim("Fern", "1"), MAY)
    fc.calls.clear()
    fc.heard(claim("Moss", "2"), JUNE)
    assert not any("won the" in str(c) for c in fc.calls) and set(fc.CROWN.board) == {"1", "2"}  # adds up
    collection = SimpleNamespace(sources=[SimpleNamespace(kind="fan_crown")])
    assert fc._hotkeys(collection) == [("fan_crown:reset_month", "Fan Crown: Reset This Month")]
    added = []
    fc._menu(None, SimpleNamespace(kind="fan_crown"), lambda label, job: added.append(label))
    assert added == ["Reset This Month"]
    fc.CROWN.reset(month_too=True)
    assert fc.CROWN.board == {} and fc.CROWN.holder is None


def test_moderators_may_take_it_off_reads_the_mod_list_and_refuses_them(fc, monkeypatch):
    from sprigcast.output import twitch_auth

    fc.MODS.update(ids=frozenset(), at=None, note="")
    s = fc._SETTINGS
    fc.look_mods(s, now=0.0)
    assert not fc.calls and fc.MODS["at"] is None  # on (the default): nothing read
    s["mods_may_take_it"] = False
    monkeypatch.setattr(twitch_auth, "has_scope", lambda scope: False)
    fc.look_mods(s, now=0.0)
    assert fc.MODS["note"] == "connect Twitch again to check moderators" and not fc.calls
    monkeypatch.setattr(twitch_auth, "has_scope", lambda scope: scope == twitch_auth.MODS_SCOPE)
    monkeypatch.setattr(twitch_auth, "moderator_ids", lambda: {"7"})
    fc.look_mods(s, now=fc.MODS_EVERY_S + 1)
    assert fc.calls[-1][0] == "read"
    recorded = fc.community.twitch_call
    monkeypatch.setattr(fc.community, "twitch_call", lambda job, *args: job(*args))
    fc.MODS["at"] = None
    fc.look_mods(s, now=0.0)
    monkeypatch.setattr(fc.community, "twitch_call", recorded)
    assert fc.MODS["ids"] == {"7"} and fc.MODS["note"] == ""
    fc.calls.clear()
    assert fc.heard(claim("Mod", "7"), MAY) == "moderators can't take it"
    assert fc.heard(claim("Fern", "1", ref="f"), MAY + 1) == "taken"
    fc.look_mods(s, now=1.0)  # read again only after MODS_EVERY_S
    s["mods_may_take_it"] = True
    fc.look_mods(s, now=2.0)
    assert fc.MODS["ids"] == frozenset()


def test_stay_on_screen_shows_an_open_crown_before_any_claim(fc):
    """(user 2026-12-08) Stay On Screen: the card never goes away; with no holder yet it says the crown is open."""
    source = create_source("fan_crown", "c", {"on_screen": "stay"})
    card = source.video_frame()
    assert card is not None and card[..., 3].any()
    fc.heard(claim(), MAY)
    assert source.video_frame()[..., 3].any()


def test_every_card_is_the_same_size(fc):
    """(user 2026-12-08 "warped or squished") a long name is drawn smaller, never a wider card."""
    short = fc.paint_fitted("Fern holds the Fan Crown", "Next challenge: 750 points", {})
    long = fc.paint_fitted("Averyveryverylongviewername holds the Fan Crown", "Next challenge: 10,000 points", {})
    assert (short.width(), short.height()) == (long.width(), long.height())


def test_the_price_starts_at_the_picked_rewards_own_cost(fc, tmp_path):
    """(user 2026-12-27 "it does not set the price itself just have the settings for how it should work") No starting
    cost to set: the crown starts at the cost the streamer gave the reward, goes up after each steal, and goes back
    to that cost when it's reset."""
    s = {**fc.FanCrownSource.defaults, "price_mode": "add", "each_capture_adds": 100, "round_to": 1}
    assert "base_cost" in fc.FanCrownSource.form_hides
    crown = fc.Crown(tmp_path / "start.json")
    crown.learn_start(800)  # read from Twitch
    assert crown.price(s) == 800
    crown.take(StreamEvent(kind="redeem", platform="twitch", user="Ash", user_id="1"), MAY, s)
    assert crown.price(s) == 900
    crown.learn_start(900)  # Twitch now shows the raised price: still starts from 800
    crown.reset()
    assert crown.price(s) == 800
    again = fc.Crown(tmp_path / "start.json")
    again.load()
    assert again.start == 800


def test_the_users_own_example_one_then_eleven_then_twenty_one(fc, tmp_path):
    """(user 2026-12-27) "if i created it and set it to 1 and add 10 when someone redeem it goes to 11 and if someone
    else does it goes up to 21": with the defaults (Round To 1) nothing rounds those numbers."""
    s = {**fc.FanCrownSource.defaults, "price_mode": "add", "each_capture_adds": 10}
    crown = fc.Crown(tmp_path / "users.json")
    crown.learn_start(1)
    assert crown.price(s) == 1
    for who, now in (("1", 11), ("2", 21), ("3", 31)):
        paid, after = crown.take(StreamEvent(kind="redeem", platform="twitch", user=f"V{who}", user_id=who), MAY, s)
        assert after == now
