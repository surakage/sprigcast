"""(user 2026-12-12) Tools → Rewards → Show In: a reward on only in the blooms picked, hidden in the rest."""

from types import SimpleNamespace

import pytest

from sprigcast import community, reward_blooms


@pytest.fixture
def rb(tmp_path, monkeypatch):
    monkeypatch.setattr(reward_blooms, "_file", lambda: tmp_path / "reward-blooms.json")
    monkeypatch.setattr(reward_blooms, "_PICKS", None)
    reward_blooms._TOLD.clear()
    reward_blooms._SEEN[0] = None
    reward_blooms._AGAIN_AT[0] = 0.0
    told = []
    monkeypatch.setattr(reward_blooms, "_tell", lambda platform, rid, on: told.append((platform, rid, on)))
    reward_blooms.told = told
    yield reward_blooms
    reward_blooms._TOLD.clear()


def garden(on_air="start"):
    from sprigcast.core.scene import Canvas, Scene, SceneCollection

    return SceneCollection(canvases=[Canvas(id="horizontal", width=1920, height=1080)],
                           scenes=[Scene(id="start", name="Starting Soon", canvas="horizontal", kind="show"),
                                   Scene(id="game", name="Live Gameplay", canvas="horizontal", kind="show")],
                           active_scenes={"horizontal": on_air})


def test_a_reward_follows_its_blooms_and_twitch_hears_only_changes(rb):
    col = garden()
    api = SimpleNamespace(col=col)
    rb.follow(api)
    assert rb.told == []  # nothing picked: rewards left alone
    rb.set_blooms("twitch", "r1", ["Live Gameplay"])
    rb.follow(api)
    assert rb.told == [("twitch", "r1", False)]  # Starting Soon: hidden
    rb.follow(api)
    assert rb.told == [("twitch", "r1", False)]  # the same bloom: no call
    col.active_scenes["horizontal"] = "game"
    rb.follow(api)
    assert rb.told[-1] == ("twitch", "r1", True)
    rb.set_blooms("twitch", "r1", [])  # Every Bloom: left alone again
    col.active_scenes["horizontal"] = "start"
    rb.follow(api)
    assert rb.told[-1] == ("twitch", "r1", True) and not rb.picked("twitch", "r1")


def test_picks_are_kept_and_a_plugins_own_rewards_are_left_to_it(rb, monkeypatch):
    rb.set_blooms("twitch", "jar", ["Live Gameplay"])
    monkeypatch.setattr(rb, "_PICKS", None)  # read again from the file
    assert rb.blooms_of("twitch", "jar") == ["Live Gameplay"]
    jar = community.OwnReward("Jar", 100)
    jar.id, jar.manages_on = "jar", True
    try:
        rb.follow(SimpleNamespace(col=garden()))
        assert rb.told == []  # Critter Catch turns it on and off
    finally:
        community._REWARDS.remove(jar)
    rb.forget("twitch", "jar")
    assert rb.blooms_of("twitch", "jar") == []


def test_a_switch_settling_and_an_unread_account_dont_look_every_second(rb, monkeypatch):
    """(Dew, build 18) the look held the window in every garden switch, and with the Twitch sign-in expired it ran
    in full every second: it waits for a switch to settle, and an account it can't judge yet is looked at every
    AGAIN_S, not every second."""
    from sprigcast.core import pacing

    rb.set_blooms("twitch", "r1", ["Live Gameplay"])
    asked = []
    monkeypatch.setattr(community, "on_this_account", lambda rid: asked.append(rid) or False)
    api = SimpleNamespace(col=garden())
    monkeypatch.setattr(pacing, "_quiet_until", rb.time.monotonic() + 5)
    rb.follow(api)
    assert asked == []  # a switch settling: later
    monkeypatch.setattr(pacing, "_quiet_until", 0.0)
    rb.follow(api)
    rb.follow(api)
    assert asked == ["r1"]  # once, not each second
    monkeypatch.setattr(rb, "_AGAIN_AT", [0.0])  # AGAIN_S later
    rb.follow(api)
    assert asked == ["r1", "r1"]
