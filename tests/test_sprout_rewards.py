"""Rewards for Sprouts (user 2026-12-22 via Petal): only SprigCast's own rewards can be picked, "No Refunds" when
Skip the request queue is on, and a reward shows or hides only when its state changes."""

from types import SimpleNamespace

import pytest

from sprigcast import community, rewards, sprout_rewards
from sprigcast.output import twitch_auth

pytestmark = pytest.mark.real_accounts  # (conftest: rewards per Twitch account, checked for real here)

LIST = [rewards.Reward("twitch", id="OURS", title="Flash Bang", cost=2500, ours=True),
        rewards.Reward("twitch", id="SKIP", title="Earthquake", cost=500, ours=True, skip_queue=True),
        rewards.Reward("twitch", id="THEIRS", title="Hydrate", cost=100, ours=False)]


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(community, "GONE", set())
    monkeypatch.setattr(community, "_PICKS_BY_ACCOUNT", None)
    for book in ("_READING", "_UNREADABLE", "_LISTED"):
        monkeypatch.setattr(community, book, set())
    monkeypatch.setattr(community, "_ASKED_AT", {})
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    monkeypatch.setattr(community, "_account", lambda: "alpha")
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: job(*args))  # in step, not on a helper
    monkeypatch.setattr(rewards, "LAST", {"twitch": list(LIST)})
    monkeypatch.setattr(rewards, "LAST_FOR", {"twitch": "alpha"})
    monkeypatch.setattr(rewards, "list_rewards", lambda platform: rewards.LAST.get(platform, []))
    calls = []
    monkeypatch.setattr(twitch_auth, "change_reward", lambda rid, *args: calls.append(("change", rid, args)))
    monkeypatch.setattr(twitch_auth, "settle", lambda rid, ref, keep: calls.append(("settle", rid, ref, keep)))
    monkeypatch.setattr(community, "GATE_ON", True)
    community.gate_clear()
    links = []
    yield SimpleNamespace(calls=calls, link=lambda sprout="s1": links.append(
        sprout_rewards.RewardLink(sprout)) or links[-1])
    for link in links:
        link.forget()


def redeem(ref, user="fern", reward_id="OURS"):
    return SimpleNamespace(kind="redeem", platform="twitch", reward_id=reward_id, ref=ref, user=user, user_id=user,
                           test=False)


def test_the_picker_lists_ours_first_and_greys_the_others_saying_why():
    rows = sprout_rewards.picker("twitch")
    assert [r["id"] for r in rows] == ["SKIP", "OURS", "THEIRS"]
    assert [r["usable"] for r in rows] == [True, True, False]
    assert rows[2]["why"] == sprout_rewards.NOT_OURS_WHY and rows[1]["why"] == ""
    assert rows[0]["tag"] == "No Refunds" and rows[0]["no_refunds"] and rows[1]["tag"] == ""
    assert sprout_rewards.picker("youtube") == []


def test_only_sprigcasts_own_reward_can_be_picked(clean):
    link = clean.link()
    assert link.pick("THEIRS") == sprout_rewards.NOT_OURS_WHY and link.id == ""
    assert link.pick("OURS") == "" and link.id == "OURS"
    assert link.matches(redeem("r1")) and not link.matches(redeem("r2", reward_id="THEIRS"))
    assert not any(c[0] == "change" for c in clean.calls)  # picking changes nothing on Twitch


def test_points_are_kept_when_it_ran_and_given_back_when_it_did_not(clean):
    link = clean.link()
    link.pick("OURS")
    assert link.admit(redeem("r1"), "sprout:s1") == ""
    link.done(redeem("r1"), ran=True)
    link.done(redeem("r2", user="moss"), ran=False)
    assert [c for c in clean.calls if c[0] == "settle"] == [("settle", "OURS", "r1", True), ("settle", "OURS", "r2", False)]


def test_a_skip_the_queue_reward_never_asks_for_a_refund(clean):
    link = clean.link()
    link.pick("SKIP")
    assert link.no_refunds
    assert link.admit(redeem("r1", reward_id="SKIP"), "sprout:s1") == ""
    assert link.admit(redeem("r2", reward_id="SKIP"), "sprout:s1") == "too fast"  # same viewer, at once
    link.done(redeem("r3", reward_id="SKIP"), ran=False)
    assert not any(c[0] == "settle" for c in clean.calls)


def test_a_too_fast_redemption_is_refunded_on_a_normal_reward(clean):
    link = clean.link()
    link.pick("OURS")
    link.admit(redeem("r1"), "sprout:s1")
    assert link.admit(redeem("r2"), "sprout:s1") == "too fast"
    assert ("settle", "OURS", "r2", False) in clean.calls


def test_a_reward_shows_or_hides_only_when_its_state_changes(clean):
    link = clean.link()
    assert not link.set_on(True)  # nothing picked
    link.pick("OURS")
    assert link.set_on(True) and not link.set_on(True) and link.set_on(False) and not link.set_on(False)
    changes = [c for c in clean.calls if c[0] == "change"]
    assert len(changes) == 2 and changes[0][2][-1] is True and changes[1][2][-1] is False
    link.pick("SKIP")  # another reward: its state isn't known, so it is sent
    assert link.set_on(False)
    assert community.managed_by_plugin("twitch", "SKIP")  # Tools > Rewards > Show In leaves it to the Sprout


def test_forget_stops_looking_for_it(clean):
    link = clean.link()
    link.pick("OURS")
    link.forget()
    assert link.reward not in community._REWARDS


def test_a_kick_link_settles_on_kick_and_is_looked_for(clean, monkeypatch):
    monkeypatch.setitem(rewards.LAST, "kick", [rewards.Reward("kick", id="K1", title="Flash Bang", ours=True)])
    settled = []
    monkeypatch.setattr(rewards, "kick_settle", lambda ids, keep: settled.append((ids, keep)))
    link = sprout_rewards.RewardLink("s2", "kick")
    try:
        assert link.pick("K1") == "" and "K1" in community.kick_reward_ids()
        event = SimpleNamespace(kind="redeem", platform="kick", reward_id="K1", ref="k-r1", user="a", user_id="a",
                                test=False)
        assert link.matches(event)
        link.done(event, ran=False)
        assert settled == [(["k-r1"], False)]
    finally:
        link.forget()
    assert "K1" not in community.kick_reward_ids()


def test_a_reward_picked_before_twitchs_list_was_read_still_plays(clean, monkeypatch):
    """24/7, build 8 (2026-12-28 23:49 CT): at opening the pick came before the account's rewards were read, gave way
    to none, and four redeems played nothing."""
    monkeypatch.setattr(rewards, "LAST", {})
    monkeypatch.setattr(rewards, "LAST_FOR", {})
    monkeypatch.setattr(community, "_READING", {"alpha"})  # (the read is under way)
    link = clean.link()
    assert link.pick("OURS") == "" and link.id == ""  # nothing of this account's known yet
    rewards.LAST["twitch"], rewards.LAST_FOR["twitch"] = list(LIST), "alpha"  # the list comes in
    assert link.catch_up() and link.id == "OURS"
    late = clean.link("s2")
    monkeypatch.setattr(rewards, "LAST", {})
    monkeypatch.setattr(rewards, "LAST_FOR", {})
    late.pick("OURS")
    assert late.id == "" and late.matches(redeem("r1")) and late.id == "OURS"  # its first redeem says it's ours
    assert not late.matches(redeem("r2", reward_id="THEIRS"))
