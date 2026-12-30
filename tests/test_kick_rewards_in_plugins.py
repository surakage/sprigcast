"""(user 2026-12-30) "ones that have twitch rewards option, make sure it as a kick reward option as well"."""
import sys
from datetime import datetime
from types import SimpleNamespace

import pytest

from sprigcast import chat_bot, community, plugin_hooks, plugin_store, rewards
from sprigcast.core import painted
from sprigcast.core.source import known_kinds
from sprigcast.events import StreamEvent

DAY = datetime(2026, 5, 14, 20, 0).timestamp()


@pytest.fixture
def load(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from sprigcast.output import twitch_auth

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(painted, "DRAW_ASIDE", False)
    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "me")
    calls, said = [], []
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: calls.append((job.__name__, *args)))
    monkeypatch.setattr(community, "say", lambda text: said.append(("twitch", text)))
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), *_, **__: said.append((places[0], text)))
    ids = []

    def one(plugin_id):
        plugin = next(p for p in plugin_store.catalog() if p.id == plugin_id)
        assert plugin_store.install(tmp_path / "plugins", plugin) is None
        ids.append(plugin_id)
        module = sys.modules[f"sprigcast_plugin_{plugin_id}"]
        module.calls, module.said = calls, said
        return module

    yield one
    plugin_hooks.output_changed("stream", None)
    for plugin_id in ids:
        module = sys.modules[f"sprigcast_plugin_{plugin_id}"]
        if hasattr(module, "_SETTINGS"):
            module._SETTINGS.clear()
        plugin_store.remove(tmp_path / "plugins", plugin_id)
        assert plugin_id not in known_kinds()


def redeem(rid, uid="1", user="Fern", ref="x", platform="kick", **more):
    return StreamEvent("redeem", platform, user=user, user_id=uid, reward_id=rid, ref=ref, **more)


@pytest.mark.parametrize("plugin_id", ["roll_call", "fan_crown", "first_five", "text_to_speech"])
def test_each_twitch_pick_has_a_kick_one(load, plugin_id):
    module = load(plugin_id)
    cls = next(c for c in vars(module).values() if isinstance(c, type) and getattr(c, "reward_picks", None))
    picks = cls.reward_picks
    for key in [k for k, (place, _r) in picks.items() if place == "twitch"]:
        place, reward = picks[f"kick_{key}"]
        assert place == "kick" and reward().platform == "kick"
        assert any(f"kick_{key}" in members for _title, members in cls.steps)


def test_roll_call_counts_the_same_number_on_two_platforms_apart(load):
    rc = load("roll_call")
    rc.BOOK = rc.Book()
    rc.REWARD.id, rc.KICK_REWARD.id = "T", "K"
    rc._SETTINGS.update(rc.RollCallSource.defaults)
    assert rc.heard(redeem("T", platform="twitch"), DAY) == "in"
    assert rc.heard(redeem("K", user="Moss"), DAY) == "in"
    assert set(rc.BOOK.rows) == {"1", "kick:1"}
    assert rc.calls[-1] == ("kick_settle", ["x"], True)
    assert [place for place, _text in rc.said] == ["twitch", "kick"]
    assert rc.heard(redeem("K", user="Moss", ref="y"), DAY) == "already" and rc.calls[-1] == ("kick_settle", ["y"], False)
    assert rc.heard(redeem("T"), DAY) is None  # the Twitch reward's id from Kick is nobody's


def test_the_crown_has_one_price_on_both(load):
    fc = load("fan_crown")
    fc.CROWN = fc.Crown()
    fc.CROWN.start = 500
    fc.REWARD.id, fc.KICK_REWARD.id = "T", "K"
    fc._SETTINGS.update(fc.FanCrownSource.defaults)
    assert fc.heard(redeem("K", user="Moss"), DAY) == "taken"
    assert fc.CROWN.holder["id"] == "kick:1" and fc.KICK_REWARD.live_cost == fc.REWARD.live_cost == 750
    assert fc.said[-1][0] == "kick"
    assert fc.heard(redeem("K", user="Moss", ref="y"), DAY) != "taken"  # already holds it
    assert fc.calls[-1] == ("kick_settle", ["y"], False)
    assert fc.heard(redeem("T", platform="twitch", ref="z"), DAY) == "taken"  # the same number, someone else
    assert fc.CROWN.holder["id"] == "1" and fc.KICK_REWARD.live_cost == 1000


def test_you_on_kick_cant_take_the_crown_when_thats_off(load, monkeypatch):
    from sprigcast.output import stream_details

    fc = load("fan_crown")
    fc.CROWN = fc.Crown()
    fc.KICK_REWARD.id = "K"
    fc._SETTINGS.update({**fc.FanCrownSource.defaults, "you_may_take_it": False})
    monkeypatch.setattr(stream_details, "account", lambda service: "sloth-bloom")
    fc._heard(redeem("K", user="Sloth_Bloom"))
    assert fc.CROWN.holder is None
    fc._heard(redeem("K", user="Moss", uid="2", ref="y"))
    assert fc.CROWN.holder["name"] == "Moss"


def test_only_a_kick_reward_starts_at_its_own_cost(load, monkeypatch):
    fc = load("fan_crown")
    fc.CROWN = fc.Crown()
    monkeypatch.setitem(rewards.LAST, "kick", [rewards.Reward(platform="kick", id="K", title="Crown", cost=80, ours=True)])
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="fan_crown", settings={
        "reward_id": "", "kick_reward_id": "K"})]))
    fc.look_now(api)
    assert fc.KICK_REWARD.id == "K" and fc.CROWN.price(fc._SETTINGS) == 80


def test_a_place_taken_on_kick_is_taken_on_twitch(load):
    ff = load("first_five")
    ff.BOARD = ff.Board()
    for i in range(5):
        ff.REWARDS[i].id, ff.KICK_REWARDS[i].id = f"T{i}", f"K{i}"
    ff._SETTINGS.update(ff.FirstFiveSource.defaults)
    assert ff.heard(redeem("K0", user="Moss"), DAY) == "taken"
    assert ("change_reward", "T0", "Moss was 1st", None, True) in ff.calls
    assert ("change_reward", "T1", "First Five: Claim 2nd Place", None, False, True) in ff.calls
    assert ff.said[-1][0] == "kick"
    assert ff.heard(redeem("T0", uid="2", platform="twitch", ref="y"), DAY) != "taken"  # gone
    assert ff.heard(redeem("T1", platform="twitch", ref="z"), DAY) == "taken"  # another person with the same number


def test_a_kick_only_stream_starts_first_five(load, monkeypatch):
    ff = load("first_five")
    ff.BOARD = ff.Board()
    ff.BOARD.places = [{"id": "kick:9", "name": "Old"}]
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="first_five", settings={
        "places": 1, "reward_id_1": "", "kick_reward_id_1": "K"})]))
    ff.look_now(api)
    assert ff._LIVE[0] is False and ff.BOARD.places
    clock = [1000.0]
    monkeypatch.setattr(community.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(plugin_hooks, "live_for_viewers", lambda: 1000.0)
    monkeypatch.setattr(ff, "live_for_viewers", lambda: 1000.0)
    ff.look_now(api)
    assert ff._LIVE[0] is False  # Twitch might still say so
    clock[0] = 1061.0
    ff.look_now(api)
    assert ff._LIVE[0] is True and ff.BOARD.places == []
    ff.BOARD.places = [{"id": "kick:1", "name": "Moss"}]
    ff.heard(StreamEvent("online", "twitch"), DAY)  # late word of the same stream: nobody loses their place
    ff.look_now(api)
    assert ff.BOARD.places


def test_new_stream_is_heard_once(monkeypatch):
    live = [None]
    monkeypatch.setattr(plugin_hooks, "live_for_viewers", lambda: live[0])
    stream = community.NewStream()
    assert not stream.look(500.0)
    live[0] = 1000.0
    assert stream.twitch(1010.0) and not stream.look(1100.0)  # Twitch said it
    live[0] = 9000.0
    assert not stream.look(9010.0) and stream.look(9061.0) and not stream.look(9100.0)
    assert not stream.twitch(9120.0)


def test_punishments_play_and_refund_on_kick(load):
    pu = load("punishments")
    pu.TRACK = pu.Tracker()
    effect = "Curtain | blackout | Game | 10 | 500 | none | off |  |  |  |  | K1"
    exercise = "Pushups | 10 | 1000 | none | off |  |  | K2"
    assert pu.parse_effects(effect)[0].kick == "K1" and pu.parse_exercises(exercise)[0].kick == "K2"
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="punishments", settings={
        **pu.PunishmentsSource.defaults, "effects": effect, "exercises": exercise})]))
    pu.look_now(api)
    assert {n: r.id for n, r in pu.KICK_REWARDS.items()} == {"Curtain": "K1", "10 Pushups": "K2"}
    assert pu.heard(redeem("K2", user="Moss"), 0.0) == "owed" and pu.calls[-1] == ("kick_settle", ["x"], True)
    assert pu.TRACK.now["place"] == "kick" and pu.said[-1][0] == "kick"
    assert pu.heard(redeem("K1", user="Moss", ref="y"), 0.0) == "effect"
    _effect, _viewer, ref = pu.TRACK.effects[0]
    pu._undo(pu._SETTINGS, ref, "Moss", "Curtain", "no Game")
    assert pu.calls[-1] == ("kick_settle", ["y"], False) and pu.said[-1][0] == "kick"
    pu.TRACK.back = [["Curtain", "Moss", "", ["kick", "z", ""]]]  # one that was waiting when SprigCast closed
    pu._give_back(pu._SETTINGS)
    assert pu.calls[-1] == ("kick_settle", ["z"], False)
    pu.TRACK.effects.clear()
    api.col.sources[0].settings["effects"] = ""
    pu.look_now(api)
    assert pu.KICK_REWARDS["Curtain"].id == ""  # its line is gone: Kick isn't asked for it


def test_text_to_speech_reads_a_kick_reward(load):
    tts = load("text_to_speech")
    tts.KICK_REWARD.__dict__["_made"] = community.KickReward("Read My Message", 300, key="tts:test")
    tts.KICK_REWARD._made.id = "K"
    said = redeem("K", text="hi all", reward="Renamed")
    settings = {**tts.TextToSpeechSource.defaults} if hasattr(tts, "TextToSpeechSource") else {}
    assert tts.from_event(said, settings) == "hi all"
    assert tts._reward_of(said) is not None and tts._reward_of(redeem("K", platform="twitch")) is None


def test_kick_points_alert_is_off_until_switched_on(load):
    al = load("alerts")
    event = redeem("K", reward="Hydrate", amount=100)
    assert not al.wanted(event, {}) and not al.wanted(event, al.AlertsSource.defaults)
    on = {**al.AlertsSource.defaults, "kick_redeem_on": True}
    assert al.wanted(event, on)
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="alerts", settings=on)]))
    al._hear_kick(api)
    assert community.hears_all_kick()
    api.col.sources = []
    al._hear_kick(api)
    assert not community.hears_all_kick()


def test_other_kick_redemptions_are_heard_once_and_never_old_ones(monkeypatch):
    from sprigcast.chat import kick
    from sprigcast.events import EVENTS

    monkeypatch.setattr(kick.KickChat, "_open", lambda self: None)
    heard = []
    monkeypatch.setattr(EVENTS, "push", heard.append)
    row = {"id": "a", "status": "pending", "reward": {"id": "theirs", "title": "Hydrate", "cost": 5},
           "redeemer": {"user_id": 1, "username": "Moss"}}
    reader = kick.KickChat()
    community.hear_kick_redeems("test", True)
    try:
        reader._got_redeems([row])  # was waiting before SprigCast looked
        reader._got_redeems([row, {**row, "id": "b"}])
        reader._got_redeems(None)  # Kick couldn't be read
        reader._got_redeems([row, {**row, "id": "b"}])
        assert [e.ref for e in heard] == ["b"]
    finally:
        community.hear_kick_redeems("test", False)


def test_boards_follow_kick_when_only_kick_is_signed_in(tmp_path, monkeypatch):
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    monkeypatch.setattr(community, "_kick_account", lambda: "moss")
    monkeypatch.setattr(community, "_account", lambda: "")
    assert community.account_file("roll_call.json").parent.name == "kick-moss"
    monkeypatch.setattr(community, "_account", lambda: "Fern")
    assert community.account_file("roll_call.json").parent.name == "twitch-fern"
