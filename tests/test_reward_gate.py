"""The spam gate every SprigCast reward goes through (user 2026-12-06 "make sure to gate all the redemptions from
being spammed")."""

from sprigcast import community
from sprigcast.events import StreamEvent


def redeem(user_id="1", ref="a", user="Fern"):
    return StreamEvent("redeem", "twitch", user=user, user_id=user_id, reward_id="R", ref=ref)


def test_a_viewer_redeeming_again_within_the_gap_is_held(monkeypatch):
    monkeypatch.setattr(community, "GATE_ON", True)
    assert community.gate(redeem(ref="a"), "first_five", now=100.0) == ""
    assert community.gate(redeem(ref="b"), "first_five", now=102.0) == "too fast"
    assert community.gate(redeem(ref="c"), "critter_catch", now=102.0) == ""  # each plugin keeps its own gap
    assert community.gate(redeem("2", ref="d", user="Moss"), "first_five", now=102.5) == ""  # others aren't held
    assert community.gate(redeem(ref="e"), "first_five", now=100.0 + community.GATE_S + 0.1) == ""


def test_spamming_doesnt_push_the_gap_further_out(monkeypatch):
    monkeypatch.setattr(community, "GATE_ON", True)
    assert community.gate(redeem(ref="a"), "roll_call", now=0.0) == ""
    for i, t in enumerate((1.0, 2.0, 3.0, 4.0)):
        assert community.gate(redeem(ref=f"s{i}"), "roll_call", now=t) == "too fast"
    assert community.gate(redeem(ref="z"), "roll_call", now=community.GATE_S + 0.1) == ""


def test_a_redemption_twitch_sends_twice_is_only_heard_once(monkeypatch):
    monkeypatch.setattr(community, "GATE_ON", True)
    assert community.gate(redeem(ref="same"), "fan_crown", now=0.0) == ""
    assert community.gate(redeem(ref="same"), "fan_crown", now=60.0) == "seen"


def test_a_held_redemption_is_refunded_without_a_chat_line(monkeypatch):
    monkeypatch.setattr(community, "GATE_ON", True)
    settled = []

    class Reward:
        def settle(self, ref, keep):
            settled.append((ref, keep))

    assert community.gated(redeem(ref="a"), "punishments", Reward()) == ""
    assert community.gated(redeem(ref="b"), "punishments", Reward()) == "too fast"
    assert community.gated(redeem(ref="a"), "punishments", Reward()) == "seen"
    assert settled == [("b", False)]  # refunded once; a repeat delivery isn't settled twice


def test_old_entries_are_forgotten_on_a_long_stream(monkeypatch):
    monkeypatch.setattr(community, "GATE_ON", True)
    for i in range(2100):
        community.gate(redeem(str(i), ref=f"r{i}"), "critter_catch", now=0.0)
    community.gate(redeem("x", ref="last"), "critter_catch", now=1000.0)
    assert len(community._GATE_REFS) == 1 and len(community._GATE_LAST) == 1
