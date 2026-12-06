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


def _ids(monkeypatch, tmp_path):
    monkeypatch.setattr(twitch_auth, "remembered_login", lambda: "me")
    monkeypatch.setattr(community, "twitch_call", lambda job, *a: job(*a))
    community.TAKEN.clear()


def test_a_reward_renamed_on_twitch_is_found_by_its_id(monkeypatch, tmp_path):
    """Dew 2026-12-06: the streamer renamed a SprigCast reward on Twitch; it's still found, not made again."""
    _ids(monkeypatch, tmp_path)
    posted = _twitch(monkeypatch, [], [])
    first = community.OwnReward("Throw a Jar", 500, key="critter_catch:jar")
    first.ensure()
    assert first.id == "new" and len(posted) == 1
    posted = _twitch(monkeypatch, [{"id": "new", "title": "Jar Toss"}], [{"id": "new", "title": "Jar Toss"}])
    again = community.OwnReward("Throw a Jar", 500, key="critter_catch:jar")  # the next time SprigCast opens
    again.ensure()
    assert again.id == "new" and not posted  # found by id, nothing made, the Twitch name left alone


def test_the_name_setting_renames_it_on_twitch(monkeypatch, tmp_path):
    _ids(monkeypatch, tmp_path)
    changed = []
    _twitch(monkeypatch, [], [])
    monkeypatch.setattr(twitch_auth, "change_reward", lambda rid, title=None, *a, **k: changed.append((rid, title)))
    reward = community.OwnReward("Throw a Jar", 500, key="critter_catch:jar")
    reward.ensure("Throw a Jar")
    reward.ensure("Throw a Jar")
    assert changed == []
    reward.ensure("Jar (SprigCast)")
    assert changed == [("new", "Jar (SprigCast)")]
    _twitch(monkeypatch, [{"id": "new", "title": "Jar (SprigCast)"}], [])
    later = community.OwnReward("Throw a Jar", 500, key="critter_catch:jar")  # renamed in settings while closed
    later.ensure("Moon Toss")
    assert later.id == "new" and changed[-1] == ("new", "Moon Toss")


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
