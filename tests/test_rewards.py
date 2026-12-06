"""Rewards (Tools → Rewards): every reward listed, ours changeable, another app's read only, words checked first."""

import pytest

from sprigcast import rewards
from sprigcast.output import twitch_auth


@pytest.fixture
def twitch(monkeypatch):
    sent = []
    rows = [{"id": "a", "title": "Throw a Jar (SprigCast)", "cost": 500, "background_color": "#BD0078",
             "is_enabled": True, "is_paused": False, "is_user_input_required": False,
             "max_per_stream_setting": {"is_enabled": True, "max_per_stream": 3},
             "global_cooldown_setting": {"is_enabled": True, "global_cooldown_seconds": 30},
             "image": None, "default_image": {"url_4x": "https://example.invalid/jar.png"}},
            {"id": "b", "title": "Viewer Attack: Rock", "cost": 150}]

    def helix_get(path_for, scope=None):
        path = path_for("42")
        return {"data": rows[:1] if "only_manageable_rewards=true" in path else rows}

    def helix_send(method, path_for, body=None, scope=None, **kw):
        sent.append((method, path_for("42"), body))
        return {"data": [{"id": "new", **(body or {})}]} if method != "DELETE" else {}

    monkeypatch.setattr(twitch_auth, "helix_get", helix_get)
    monkeypatch.setattr(twitch_auth, "helix_send", helix_send)
    monkeypatch.setattr(rewards, "_art_folder", lambda: None)
    return sent


def test_every_reward_is_listed_ours_first_with_its_limits(twitch):
    found = rewards.list_rewards("twitch")
    jar, rock = found
    assert (jar.title, jar.ours, jar.max_per_stream, jar.cooldown_s, jar.color) == \
        ("Throw a Jar (SprigCast)", True, 3, 30, "#BD0078")
    assert jar.image.endswith("jar.png") and not rock.ours
    assert rewards.titles("twitch") == ["Throw a Jar (SprigCast)"]  # a plugin's picker: ours only


def test_a_new_reward_sends_every_setting(twitch):
    made = rewards.save(rewards.Reward("twitch", title="Hydrate", cost=50, prompt="Drink!", color="#00AA88",
                                       ask_text=True, max_per_viewer=1, cooldown_s=60))
    method, path, body = twitch[-1]
    assert method == "POST" and made.id == "new" and made.ours
    assert body["is_user_input_required"] and body["max_per_user_per_stream"] == 1
    assert body["global_cooldown_seconds"] == 60 and not body["is_max_per_stream_enabled"]


def test_another_apps_reward_is_read_only(twitch):
    rock = rewards.list_rewards("twitch")[1]
    with pytest.raises(rewards.RewardError, match="(?i)another app"):
        rewards.save(rock)
    with pytest.raises(rewards.RewardError, match="(?i)another app"):
        rewards.delete(rock)
    assert not twitch


def test_words_are_checked_before_anything_is_sent(twitch):
    others = rewards.list_rewards("twitch")
    clash = rewards.Reward("twitch", title="viewer attack: rock", cost=10)
    assert "another app" in rewards.check(clash, others)
    assert "45 letters" in rewards.check(rewards.Reward("twitch", title="x" * 46), others)
    assert "50 letters" in rewards.check(rewards.Reward("kick", title="x" * 51), others)
    assert rewards.check(rewards.Reward("kick", title="x" * 50), others) == ""
    assert "at least 1" in rewards.check(rewards.Reward("twitch", title="Free", cost=0), others)


def test_kick_has_its_own_fields(monkeypatch):
    r = rewards._kick_reward({"id": 7, "title": "Hug", "cost": 20, "description": "A hug", "can_manage": True})
    assert (r.id, r.prompt, r.ours) == ("7", "A hug", True)
    body = rewards._kick_body(r)
    assert body["description"] == "A hug" and "max_per_stream" not in body


def test_a_name_freed_on_twitch_since_the_list_was_read_can_be_used(twitch, monkeypatch):
    """User 2026-12-06: deleted another app's "Barrel roll" on Twitch, then renaming ours to it still said taken
    (the window's list was old). A clash is checked again against a fresh list before saying no."""
    old = rewards.list_rewards("twitch")
    ours = old[0]
    ours.title = "Viewer Attack: Rock"  # taken in the old list...
    fresh = [r for r in old if r.ours]  # ...but gone from Twitch now
    monkeypatch.setattr(rewards, "list_rewards", lambda platform: fresh)
    saved = rewards.save(ours, old)
    assert twitch[-1][0] == "PATCH" and saved.title == "Viewer Attack: Rock"
    still = [*fresh, rewards.Reward("twitch", id="b", title="Viewer Attack: Rock", ours=False)]
    monkeypatch.setattr(rewards, "list_rewards", lambda platform: still)
    with pytest.raises(rewards.RewardError, match="another app"):
        rewards.save(ours, old)
