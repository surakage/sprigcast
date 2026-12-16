"""(Dew, build 16 game test 2026-12-16) A picked reward deleted on Twitch: SprigCast tried to change it 23 times and
the log never said which. Now Twitch's 404 is said once, by the reward's name, and the reward is left alone."""

import logging

import pytest

from sprigcast import community, rewards
from sprigcast.output import twitch_auth


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(community, "GONE", set())
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: job(*args))  # in step, not on a helper
    monkeypatch.setattr(rewards, "LAST", {"twitch": [rewards.Reward("twitch", id="R1", title="Throw a Jar")]})


def test_a_reward_gone_on_twitch_is_said_once_by_name_and_left_alone(monkeypatch, caplog):
    tries = []

    def change(reward_id, *args):
        tries.append(reward_id)
        raise twitch_auth.NotFound("Not Found")

    monkeypatch.setattr(twitch_auth, "change_reward", change)
    reward = community.OwnReward("Jar plugin title", 100, key="test-gone")
    try:
        reward.ensure(picked="R1")
        assert reward.id == "R1"
        with caplog.at_level(logging.INFO, logger=community.log.name):
            reward.change(paused=False, enabled=True)
            reward.change(paused=False, enabled=False)  # nothing picked any more: not asked again
            reward.ensure(picked="R1")  # the setting still names it: stays unpicked
            reward.change(enabled=True)
        assert tries == ["R1"] and reward.id == ""
        said = [r.getMessage() for r in caplog.records if "gone on Twitch" in r.getMessage()]
        assert len(said) == 1 and '"Throw a Jar"' in said[0]
        reward.ensure(picked="R2")  # another picked: used again
        assert reward.id == "R2"
    finally:
        community._REWARDS.remove(reward)


def test_twitch_404_is_not_found(monkeypatch):
    import io
    import urllib.error

    def boom(*a, **k):
        raise urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b'{"message": "Not Found"}'))

    monkeypatch.setattr(twitch_auth.urllib.request, "urlopen", boom)
    with pytest.raises(twitch_auth.NotFound):
        twitch_auth._send("PATCH", "/x", {}, "tok", "cid")
