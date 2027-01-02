"""A reward another app made with the same name: said in plain words, nothing made under another name beside it."""

import pytest

from sprigcast import community
from sprigcast.output import twitch_auth


@pytest.fixture(autouse=True)
def _no_saved_ids(monkeypatch, tmp_path):
    monkeypatch.setattr(community, "_ids_file", lambda: tmp_path / "reward-ids.json")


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


def test_a_plugin_never_makes_its_own_reward(monkeypatch):
    """User 2026-12-08: plugins don't make rewards; you make them in Tools > Rewards and pick one."""
    posted = _twitch(monkeypatch, [], [])
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "me")
    monkeypatch.setattr(community, "twitch_call", lambda job, *a: job(*a))
    reward = community.OwnReward("Shake", 100)
    reward.ensure()
    assert reward.id == "" and not posted
    reward.ensure(picked="mine-1")
    assert reward.id == "mine-1" and not posted
    reward.ensure(picked="")  # None picked: nothing heard
    assert reward.id == ""


def _ids(monkeypatch, tmp_path):
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "me")
    monkeypatch.setattr(community, "_account", lambda: "me")
    monkeypatch.setattr(community, "twitch_call", lambda job, *a: job(*a))
    community.TAKEN.clear()


def test_the_reward_a_plugin_made_before_stays_picked(monkeypatch, tmp_path):
    """An older setup (no reward picked yet) keeps using the reward the plugin made, found by its id."""
    _ids(monkeypatch, tmp_path)
    posted = _twitch(monkeypatch, [], [])
    community._remember("critter_catch:jar", "old-1", "Throw a Jar")
    again = community.OwnReward("Throw a Jar", 500, key="critter_catch:jar")
    again.ensure()
    assert again.id == "old-1" and not posted
    again.ensure(picked="")  # the streamer picked None
    assert again.id == ""


def test_a_title_the_plugin_changes_later_goes_to_twitch(monkeypatch, tmp_path):
    _ids(monkeypatch, tmp_path)
    changed = []
    _twitch(monkeypatch, [], [])
    monkeypatch.setattr(twitch_auth, "change_reward", lambda rid, title=None, *a, **k: changed.append((rid, title)))
    reward = community.OwnReward("Throw a Jar", 500, key="critter_catch:jar")
    reward.ensure("Throw a Jar", picked="mine")
    reward.ensure("Throw a Jar", picked="mine")
    assert changed == []  # picking never renames your reward
    reward.ensure("Jar (SprigCast)", picked="mine")
    assert changed == [("mine", "Jar (SprigCast)")]


def test_reward_choices_list_ours(monkeypatch, tmp_path):
    from sprigcast import rewards

    _ids(monkeypatch, tmp_path)
    monkeypatch.setattr(community, "_LISTED", {"twitch"})
    monkeypatch.setitem(rewards.LAST, "twitch", [rewards.Reward("twitch", id="b", title="Banana", ours=True),
                                                 rewards.Reward("twitch", id="x", title="Theirs", ours=False),
                                                 rewards.Reward("twitch", id="a", title="Apple", ours=True)])
    assert community.twitch_reward_choices() == [("", "None"), ("a", "Apple"), ("b", "Banana")]
    reward = community.OwnReward("Apple", 1)
    reward.id = "a"
    assert community.picked_reward({}, "reward_id", reward) == "a"
    assert community.picked_reward({"reward_id": ""}, "reward_id", reward) == ""


def test_critter_catch_has_reward_name_settings():
    from sprigcast.app.settings_dialog import LABELS
    from sprigcast.store import critter_catch

    for jar in critter_catch.JARS:
        assert critter_catch.CritterCatchSource.defaults[f"{jar}_title"].startswith("Throw a")
        assert f"{jar}_title" in LABELS


def test_our_own_reward_with_a_note_after_the_name_is_found(monkeypatch):
    """Dew, 2026-12-06: "Throw a Jar (SprigCast)" was named by hand in an edited plugin copy, since StreamBridge
    has "Throw a Jar". With the plain name back in settings, ours is used, not refused or made again."""
    ours = [{"id": "j", "title": "Throw a Jar (SprigCast)"}, {"id": "h", "title": "Throw a Honey Jar (SprigCast)"}]
    posted = _twitch(monkeypatch, ours, [*ours, {"id": "sb", "title": "Throw a Jar"}])
    assert twitch_auth.make_reward("Throw a Jar", 500) == "j" and not posted
    assert twitch_auth.make_reward("Throw a Honey Jar", 1500) == "h" and not posted


def test_rewards_made_at_once_at_start_all_keep_their_ids(monkeypatch, tmp_path):
    """Dew, build 50: plugins made their rewards together at start and reward-ids.json kept 7 of 9 (Windows
    refused one write while another had the file). Each read-change-write is one at a time now."""
    import threading

    from sprigcast import community

    monkeypatch.setattr(community, "_ids_file", lambda: tmp_path / "reward-ids.json")
    monkeypatch.setattr(community, "_account", lambda: "me")
    threads = [threading.Thread(target=community._remember, args=(f"r{i}", f"id{i}", f"Title {i}"))
               for i in range(9)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    kept = community.load_json(tmp_path / "reward-ids.json")["me"]
    assert sorted(kept) == [f"r{i}" for i in range(9)]
    assert not list(tmp_path.glob("*.tmp"))


def test_a_refused_swap_is_tried_again(monkeypatch, tmp_path):
    from pathlib import Path

    from sprigcast import community

    real, refused = Path.replace, []

    def flaky(self, target):
        if not refused:
            refused.append(1)
            raise PermissionError(32, "in use")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    community.save_json(tmp_path / "x.json", {"a": 1})
    assert refused and community.load_json(tmp_path / "x.json") == {"a": 1}


def test_the_sign_in_is_read_once_in_a_while_and_at_once_after_a_change(monkeypatch):
    """User's live 2026-12-31: Streamer Punishments read it once per reward each second on the window's thread, and
    one read held the window 460 ms."""
    from sprigcast import community
    from sprigcast.output import twitch_auth

    reads, now = [], [100.0]
    login = ["one"]
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: reads.append(1) or login[0])
    monkeypatch.setattr(community.time, "monotonic", lambda: now[0])
    assert [community._account() for _ in range(20)] == ["one"] * 20 and len(reads) == 1
    login[0] = "two"
    monkeypatch.setattr(twitch_auth, "login_changes", twitch_auth.login_changes + 1)  # as a sign-in does
    assert community._account() == "two" and len(reads) == 2
    now[0] += 6
    assert community._account() == "two" and len(reads) == 3
