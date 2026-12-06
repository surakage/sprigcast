"""A reward another app made with the same name: said in plain words, nothing made under another name beside it."""

import pytest

from sprigcast import community
from sprigcast.output import twitch_auth


def _twitch(monkeypatch, ours, everyone, post_error=None):
    posted = []

    def helix_get(path_for, scope=None):
        path = path_for("42")
        return {"data": ours if "only_manageable_rewards=true" in path else everyone}

    def helix_send(method, path_for, body=None, scope=None, **kw):
        if post_error:
            raise twitch_auth.TwitchAuthError(post_error)
        posted.append(body)
        return {"data": [{"id": "new"}]}

    monkeypatch.setattr(twitch_auth, "helix_get", helix_get)
    monkeypatch.setattr(twitch_auth, "helix_send", helix_send)
    return posted


def test_our_own_reward_is_found_again(monkeypatch):
    posted = _twitch(monkeypatch, [{"id": "r1", "title": "Blackout"}], [{"id": "r1", "title": "Blackout"}])
    assert twitch_auth.make_reward("blackout ", 100) == "r1" and not posted


def test_another_apps_reward_of_that_name_blocks_it_in_plain_words(monkeypatch):
    posted = _twitch(monkeypatch, [], [{"id": "sb", "title": "Blackout"}])
    with pytest.raises(twitch_auth.RewardTaken) as caught:
        twitch_auth.make_reward("Blackout", 100)
    assert not posted
    assert '"Blackout"' in str(caught.value) and "another app" in str(caught.value)


def test_twitchs_own_duplicate_answer_reads_the_same(monkeypatch):
    _twitch(monkeypatch, [], [], post_error="CREATE_CUSTOM_REWARD_DUPLICATE_REWARD")
    with pytest.raises(twitch_auth.RewardTaken):
        twitch_auth.make_reward("Pixelate", 100)


def test_a_new_name_is_made(monkeypatch):
    posted = _twitch(monkeypatch, [], [{"id": "sb", "title": "Hydrate"}])
    assert twitch_auth.make_reward("Barrel roll", 300) == "new" and posted[0]["title"] == "Barrel roll"


def test_the_plugin_status_names_the_blocked_reward(monkeypatch):
    _twitch(monkeypatch, [], [{"id": "sb", "title": "Blackout"}, {"id": "sb2", "title": "Pixelate"}])
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "me")
    monkeypatch.setattr(community, "twitch_call", lambda job, *a: job(*a))
    community.TAKEN.clear()
    rewards = [community.OwnReward("Blackout", 100), community.OwnReward("Pixelate", 100),
               community.OwnReward("Shake", 100)]
    for r in rewards:
        r.ensure()
    words = community.taken_words(r.title for r in rewards)
    assert words.startswith('Twitch already has a reward named "Blackout"') and "(1 more like it.)" in words
    assert rewards[2].id == "new"
    community.TAKEN.clear()
    assert community.taken_words(r.title for r in rewards) == ""
