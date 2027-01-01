"""(Dew, build 16 game test 2026-12-16) A picked reward deleted on Twitch: SprigCast tried to change it 23 times and
the log never said which. Now Twitch's 404 is said once, by the reward's name, and the reward is left alone."""

import logging

import pytest

from sprigcast import community, rewards
from sprigcast.output import twitch_auth

pytestmark = pytest.mark.real_accounts  # (conftest: rewards per Twitch account, checked for real here)


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(community, "GONE", set())
    monkeypatch.setattr(community, "_PICKS_BY_ACCOUNT", None)
    for book in ("_READING", "_UNREADABLE"):
        monkeypatch.setattr(community, book, set())
    monkeypatch.setattr(community, "_ASKED_AT", {})
    monkeypatch.setattr(community, "_BOARDS", [])
    monkeypatch.setattr(community, "_BOARDS_FOR", [""])
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    monkeypatch.setattr(community, "_account", lambda: ACCOUNT[0])
    monkeypatch.setattr(rewards, "LAST_FOR", {"twitch": "alpha"})
    monkeypatch.setattr(rewards, "list_rewards", lambda platform: LISTS[ACCOUNT[0]])
    ACCOUNT[0] = "alpha"
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: job(*args))  # in step, not on a helper
    monkeypatch.setattr(rewards, "LAST", {"twitch": [rewards.Reward("twitch", id="R1", title="Throw a Jar")]})


ACCOUNT = ["alpha"]
LISTS: dict = {}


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
        said = [r.getMessage() for r in caplog.records if "has no reward" in r.getMessage()]
        assert len(said) == 1 and '"Throw a Jar"' in said[0]
        rewards.LAST["twitch"].append(rewards.Reward("twitch", id="R2", title="Throw a Jar"))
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


def test_rewards_follow_the_signed_in_twitch_account(monkeypatch):
    """(user 2026-12-16) Signed in as another account, the first one's rewards aren't used; signed out, none are;
    the first account again: its rewards come back as they were, even if another was picked meanwhile."""
    changes = []
    monkeypatch.setattr(twitch_auth, "change_reward", lambda reward_id, *args: changes.append(reward_id))
    a = [rewards.Reward("twitch", id="A1", title="Jar")]
    b = [rewards.Reward("twitch", id="B1", title="Jar")]
    LISTS.update(alpha=a, beta=b)

    def read_now(platform):  # the list read in step for whoever is signed in
        rewards.LAST["twitch"], rewards.LAST_FOR["twitch"] = LISTS[ACCOUNT[0]], ACCOUNT[0]
        return LISTS[ACCOUNT[0]]

    monkeypatch.setattr(rewards, "list_rewards", read_now)
    rewards.LAST["twitch"] = a
    reward = community.OwnReward("Jar", 100, key="test-accounts")
    try:
        reward.ensure(picked="A1")
        assert reward.id == "A1"
        ACCOUNT[0] = ""  # signed out
        reward.ensure(picked="A1")
        assert reward.id == ""
        ACCOUNT[0] = "beta"
        reward.ensure(picked="A1")  # alpha's: not used (beta's list read now)
        reward.change(enabled=True)
        assert reward.id == "" and changes == []
        reward.ensure(picked="B1")  # beta picks its own
        assert reward.id == "B1"
        ACCOUNT[0] = "alpha"
        reward.ensure(picked="B1")  # the setting says beta's: alpha's own comes back
        assert reward.id == "A1"
        ACCOUNT[0] = "beta"
        reward.ensure(picked="A1")
        assert reward.id == "B1"
    finally:
        community._REWARDS.remove(reward)


def test_boards_follow_the_signed_in_twitch_account(tmp_path):
    """(user 2026-12-16 "yes") Plugin boards are per Twitch account: today's file moves to the account whose rewards
    are in reward-ids.json (a backup kept); another account gets its own; signed out, the board is empty and paused."""
    import json

    (tmp_path / "reward-ids.json").write_text(json.dumps({"alpha": {"a": {"id": "A1"}}, "beta": {}}), "utf-8")
    (tmp_path / "board.json").write_text(json.dumps({"rows": {"u1": 5}}), "utf-8")

    class Board:
        def __init__(self, path=None):
            self.path = path
            self.rows = dict(community.load_json(path).get("rows") or {})

    ACCOUNT[0] = "beta"  # signed in as the other account: it doesn't take alpha's board
    board = community.board("board.json", Board(community.account_file("board.json")), Board.__init__)
    assert board.rows == {} and (tmp_path / "board.json").exists()
    board.rows["u2"] = 1
    community.save_json(board.path, {"rows": board.rows})
    ACCOUNT[0] = "alpha"
    community.follow_accounts()
    assert board.rows == {"u1": 5} and not (tmp_path / "board.json").exists()
    assert (tmp_path / "board.json.before-accounts").exists()
    ACCOUNT[0] = ""
    community.follow_accounts()
    assert board.rows == {} and board.path is None  # paused: nothing written
    ACCOUNT[0] = "beta"
    community.follow_accounts()
    assert board.rows == {"u2": 1}


def test_a_picked_reward_is_logged_by_its_plugin(caplog):
    """(Dew, build 16 PC log) "community: a plugin reward picked" 114 times named nothing: the line names the plugin's
    key, never the reward's title or id."""
    LISTS["alpha"] = [rewards.Reward("twitch", id="R1", title="Throw a Jar")]
    reward = community.OwnReward("Throw a Jar", 100, key="critter_catch:jar")
    try:
        with caplog.at_level(logging.INFO, logger="sprigcast.community"):
            reward.ensure(picked="R1")
            reward.ensure(picked="")
    finally:
        community._REWARDS.remove(reward)
    said = [r.getMessage() for r in caplog.records if r.getMessage().startswith("community:")]
    assert said == ["community: critter_catch:jar's reward picked", "community: critter_catch:jar's reward unpicked"]
    assert "R1" not in caplog.text and "Throw a Jar" not in caplog.text
