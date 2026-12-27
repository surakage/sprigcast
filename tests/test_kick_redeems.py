"""Kick channel rewards for plugins (user 2026-12-08: Critter Catch on Kick by channel redemption): a plugin's own
Kick reward (community.KickReward), its waiting redemptions read from Kick and passed on as redeem events once, and
accepted or refunded through Kick's API."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtWidgets import QApplication

from sprigcast import community, rewards
from sprigcast.chat import kick
from sprigcast.events import EVENTS

# Kick's own example (KickDevDocs events/event-types.md, channel.reward.redemption.updated)
ROW = {"id": "01KBHE78QE4HZY1617DK5FC7YD", "user_input": "unban me", "status": "pending",
       "redeemed_at": "2025-12-02T22:54:19.323Z",
       "reward": {"id": "01KBHE7RZNHB0SKDV1H86CD4F3", "title": "Throw a Jar", "cost": 1000, "description": ""},
       "redeemer": {"user_id": 123, "username": "fern-player", "is_verified": False, "profile_picture": "",
                    "channel_slug": "fern_player"}}


@pytest.fixture
def heard():
    QApplication.instance() or QApplication([])
    got = []
    EVENTS.listen(got.append)
    yield got
    EVENTS.unlisten(got.append)


@pytest.fixture
def inline(monkeypatch, tmp_path):
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: job(*args))
    monkeypatch.setattr(community, "_ids_file", lambda: tmp_path / "reward-ids.json")
    before = list(community._REWARDS)
    yield
    community._REWARDS[:] = before


def test_a_kick_redemption_becomes_a_redeem_event():
    event = kick.redeem_from_kick(ROW)
    assert (event.kind, event.platform, event.user, event.user_id) == ("redeem", "kick", "fern-player", "123")
    assert (event.reward, event.reward_id, event.amount, event.text) == ("Throw a Jar", ROW["reward"]["id"], 1000,
                                                                         "unban me")
    assert event.ref == ROW["id"] and event.id == f"kick-redeem-{ROW['id']}"
    assert kick.event_from_kick("channel.reward.redemption.updated", ROW).kind == "redeem"
    # accepted or refunded later: not a new redemption
    assert kick.event_from_kick("channel.reward.redemption.updated", {**ROW, "status": "accepted"}) is None


def test_waiting_redemptions_of_our_rewards_go_out_once(heard, inline, monkeypatch):
    monkeypatch.setattr(kick.KickChat, "_open", lambda self: None)
    jar = community.KickReward("Throw a Jar", 1000)
    jar.id = ROW["reward"]["id"]
    reader = kick.KickChat()
    other = {**ROW, "id": "other-1", "reward": {**ROW["reward"], "id": "someone-elses"}}
    reader._got_redeems([ROW, other])
    reader._got_redeems([ROW])  # still waiting: listed again
    assert [e.ref for e in heard if e.platform == "kick"] == [ROW["id"]]


def test_nothing_is_asked_of_kick_without_a_kick_reward(inline, monkeypatch):
    monkeypatch.setattr(kick.KickChat, "_open", lambda self: None)
    community._REWARDS[:] = [r for r in community._REWARDS if getattr(r, "platform", "twitch") != "kick"]
    asked = []
    monkeypatch.setattr(rewards, "kick_pending", lambda: asked.append(1) or [])
    QApplication.instance() or QApplication([])
    kick.KickChat()._look_for_redeems()
    assert asked == []


def test_the_picked_reward_is_used_and_redemptions_settled(inline, monkeypatch):
    saved, settled = [], []
    listed = [rewards.Reward(platform="kick", id="k-1", title="Throw a Jar", cost=1000, ours=True)]
    monkeypatch.setattr(rewards, "_kick_list", lambda: listed)

    def save(r):
        saved.append(r)
        return rewards.Reward(**{**r.to_dict(), "id": r.id or "k-new", "ours": True})

    monkeypatch.setattr(rewards, "_kick_save", save)
    monkeypatch.setattr(rewards, "kick_settle", lambda ids, keep: settled.append((ids, keep)))
    jar = community.KickReward("Throw a Jar", 1000, key="critter jar")
    jar.ensure()
    assert jar.id == "" and saved == []  # never made (user 2026-12-08: you pick one made in Tools > Rewards)
    jar.ensure(picked="k-1")
    assert jar.id == "k-1" and saved == []
    assert "k-1" in community.kick_reward_ids()
    jar.settle("r-9", False)
    assert settled == [(["r-9"], False)]
    jar.ensure(cost=500)  # (user 2026-12-27) a plugin never sets a reward's cost: Kick keeps its own
    assert saved == []
    jar.ensure(cost=500, set_cost=True)  # only Fan Crown's rising price asks for it
    assert saved[-1].id == "k-1" and saved[-1].cost == 500

    community._remember("spawn", "k-old", "Spawn a Critter", account="kick")
    spawn = community.KickReward("Spawn a Critter", 300, key="spawn")
    spawn.ensure()  # never picked: the one it made before
    assert spawn.id == "k-old"


def test_pending_list_and_settle_calls(monkeypatch):
    from sprigcast.output import stream_details as sd

    calls = []

    def call(method, url, token, body=None, **_):
        calls.append((method, url.replace(sd.KICK_API, ""), body))
        return {"data": [{"reward": ROW["reward"], "redemptions": [{"id": "a"}, {"id": "b"}]}, ROW]}

    monkeypatch.setattr(rewards, "_kick", lambda fn: fn("token"))
    monkeypatch.setattr(sd, "_call", call)
    rows = rewards.kick_pending()
    assert [r["id"] for r in rows] == ["a", "b", ROW["id"]] and rows[0]["reward"]["id"] == ROW["reward"]["id"]
    rewards.kick_settle(["a", "b"], True)
    rewards.kick_settle(["c"], False)
    assert calls[1:] == [("POST", "/channels/rewards/redemptions/accept", {"ids": ["a", "b"]}),
                         ("POST", "/channels/rewards/redemptions/reject", {"ids": ["c"]})]
