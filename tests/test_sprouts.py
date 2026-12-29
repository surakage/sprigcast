"""Sprouts (sprouts.py): what starts one, its steps, what goes back after, the line and Stop."""

import time

import pytest
from PySide6.QtCore import QCoreApplication
from test_control_native import _api

from sprigcast import chat_bot, chat_extras, community, plugin_hooks, sprouts
from sprigcast.chat import ChatMessage
from sprigcast.core.scene import SourceConfig
from sprigcast.events import StreamEvent


@pytest.fixture
def api(monkeypatch):
    api, _host = _api()
    monkeypatch.setattr(community, "window_api", lambda: api)
    monkeypatch.setattr(community, "GATE_ON", False)
    community._HOLDS.clear()
    community._OTHER_AT[0] = -1e9
    return api


@pytest.fixture
def said(monkeypatch):
    out = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=(), **_k: out.append((text, list(places))))
    return out


def _until(ok, seconds=5.0):
    end = time.monotonic() + seconds
    while not ok():
        assert time.monotonic() < end, "it never happened"
        app = QCoreApplication.instance()
        if app is not None:  # (made by an earlier test) the runs ask the window's thread
            app.processEvents()
        time.sleep(0.005)


def _idle():
    _until(lambda: not sprouts.RUNNING)


def _sprout(do, when=(), **more):
    return sprouts.save({"name": "Flash Bang", "when": list(when), "do": list(do), **more})


def _muted(api, name="Mic"):
    return api._sound({"sound": name}).settings.get("muted", False)


def _line(text, user="Fern", platform="twitch", **more):
    return ChatMessage(platform=platform, user=user, text=text, user_id=user.lower(), **more)


SAY = {"kind": "say", "words": "{user} did it"}
COMMAND = {"kind": "command", "word": "!Flash"}


def test_a_saved_sprout_has_safe_values():
    got = sprouts.clean({"name": " Hi ", "when": [COMMAND, {"kind": "nope"}, {"kind": "every", "minutes": 0}],
                         "do": [{"kind": "wait", "seconds": "x"}, {"kind": "tint", "color": "red", "for_s": 9999}, 5],
                         "viewer_wait_s": -4})
    assert got["when"][0] == {"kind": "command", "word": "flash", "more": "", "places": list(sprouts.PLACES), "who": "everyone",
                              "cost": 0}
    assert got["when"][1]["minutes"] == 1 and got["viewer_wait_s"] == 0 and got["on"]
    assert got["do"][0]["seconds"] == 5 and got["do"][1]["color"] == "#ff4040" and got["do"][1]["for_s"] == 600
    assert sprouts.clean(got) == got


def test_a_command_with_a_big_step_starts_as_mods_only():
    bloom = {"kind": "bloom", "bloom": "BRB"}
    assert sprouts.clean({"when": [COMMAND], "do": [bloom]})["when"][0]["who"] == "moderators"
    assert sprouts.clean({"when": [{**COMMAND, "who": "everyone"}], "do": [bloom]})["when"][0]["who"] == "everyone"


def test_mute_goes_back_when_its_time_is_up(api):
    sprouts.offer(sprouts.Run(_sprout([{"kind": "mute", "sound": "Mic", "for_s": 0.3}]), "follow"))
    _until(lambda: _muted(api))
    _idle()
    assert not _muted(api) and not sprouts.HELD


def test_the_other_way_mutes_or_unmutes_and_goes_back(api):
    for before in (False, True):
        api._sound({"sound": "Mic"}).settings["muted"] = before
        sprouts.offer(sprouts.Run(_sprout([{"kind": "mute", "sound": "Mic", "flip": True, "for_s": 0.3}]), "follow"))
        _until(lambda before=before: _muted(api) != before)
        _idle()
        assert _muted(api) == before


def test_stop_puts_everything_back_at_once(api):
    s = _sprout([{"kind": "mute", "sound": "Mic", "for_s": 600}, {"kind": "wait", "seconds": 600}, SAY])
    sprouts.offer(sprouts.Run(s, "follow"))
    _until(lambda: _muted(api))
    assert sprouts.stop(s["id"]) == 1
    _idle()
    assert not _muted(api)


def test_a_later_step_that_fails_still_puts_things_back(api, said):
    sprouts.offer(sprouts.Run(_sprout([{"kind": "mute", "sound": "Mic", "for_s": 0.2},
                                       {"kind": "sound", "sound": "No Such Sound"}, SAY]), "follow"))
    _until(lambda: _muted(api))
    _idle()
    assert not _muted(api) and not said  # a viewer's run ends at the failure


def test_a_stream_sprout_goes_on_past_a_failure(api, said, monkeypatch):
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch"})
    sprouts.offer(sprouts.Run(_sprout([{"kind": "sound", "sound": "No Such Sound"},
                                       {"kind": "say", "words": "We are live"}]), "live"))
    _idle()
    assert said == [("We are live", ["twitch"])]


def test_two_runs_holding_the_same_sound(api):
    one = _sprout([{"kind": "mute", "sound": "Mic", "for_s": 0.3}], one_at_a_time=False)
    two = _sprout([{"kind": "mute", "sound": "Mic", "for_s": 0.8}], one_at_a_time=False)
    sprouts.offer(sprouts.Run(one, "follow"))
    _until(lambda: _muted(api))
    sprouts.offer(sprouts.Run(two, "follow"))
    _until(lambda: len(sprouts.RUNNING) == 1)
    assert _muted(api)  # the first ended, the second still holds it
    _idle()
    assert not _muted(api)


def test_what_you_changed_meanwhile_is_left(api):
    sprouts.offer(sprouts.Run(_sprout([{"kind": "volume", "sound": "Mic", "db": -30, "for_s": 0.4}]), "follow"))
    _until(lambda: api._sound({"sound": "Mic"}).settings.get("volume_db") == -30)
    api.run("sound.volume", {"sound": "Mic", "db": -3})
    _idle()
    assert api._sound({"sound": "Mic"}).settings["volume_db"] == -3


def test_a_mute_you_had_on_stays_on(api):
    api.run("sound.mute", {"sound": "Mic", "muted": True})
    sprouts.offer(sprouts.Run(_sprout([{"kind": "mute", "sound": "Mic", "for_s": 0.5}]), "follow"))
    _idle()
    assert _muted(api)


def test_a_crash_leaves_nothing_muted(api, monkeypatch, tmp_path):
    monkeypatch.setattr(sprouts, "_path", lambda name=sprouts.FILE: tmp_path / name)
    sprouts.offer(sprouts.Run(_sprout([{"kind": "mute", "sound": "Mic", "for_s": 600}]), "follow"))
    _until(lambda: (tmp_path / sprouts.HELD_FILE).exists())
    kept = (tmp_path / sprouts.HELD_FILE).read_text("utf-8")
    sprouts.stop()
    _idle()
    api.run("sound.mute", {"sound": "Mic", "muted": True})  # as the garden was saved when it crashed
    (tmp_path / sprouts.HELD_FILE).write_text(kept, "utf-8")
    sprouts.put_back_leftovers()
    assert not _muted(api)


def test_bloom_goes_back_and_a_bloom_you_picked_is_left(api):
    before = api.run("bloom.current", {})["onAir"]
    s = _sprout([{"kind": "bloom", "bloom": "BRB", "for_s": 0.3}])
    sprouts.offer(sprouts.Run(s, "follow"))
    _until(lambda: api.run("bloom.current", {})["onAir"] != before)
    _idle()
    assert api.run("bloom.current", {})["onAir"] == before


def test_one_line_in_turn_and_a_gift_is_never_dropped(api):
    slow = _sprout([{"kind": "wait", "seconds": 600}], viewer_wait_s=0)
    for n in range(sprouts.MOST_WAITING + 5):
        sprouts.offer(sprouts.Run(slow, "follow", sprouts.Who("twitch", f"v{n}")))
    assert len(sprouts.RUNNING) == 1 and len(sprouts.WAITING) == sprouts.MOST_WAITING
    assert sprouts.offer(sprouts.Run(slow, "gift", sprouts.Who("tiktok", "rose"), paid=True)) == ""
    assert sprouts.WAITING[-1].who.user == "rose"
    going = sprouts.RUNNING[0]
    sprouts.stop(slow["id"])
    _until(lambda: going not in sprouts.RUNNING)
    sprouts._next()
    assert sprouts.RUNNING[0].who.user == "v1"  # the next in line


def test_the_line_is_shared_with_the_redemption_plugins(api):
    community.stage_hold("punishments", 60)
    sprouts.offer(sprouts.Run(_sprout([{"kind": "wait", "seconds": 0.1}]), "follow"))
    assert not sprouts.RUNNING and len(sprouts.WAITING) == 1
    community._HOLDS.clear()
    sprouts._next()
    assert not sprouts.WAITING
    _idle()


def test_a_stream_sprout_never_waits_in_the_line(api):
    sprouts.offer(sprouts.Run(_sprout([{"kind": "wait", "seconds": 600}]), "follow"))
    sprouts.offer(sprouts.Run(_sprout([{"kind": "wait", "seconds": 600}]), "live"))
    assert len(sprouts.RUNNING) == 2


def _points(monkeypatch, amount):
    data = chat_bot.load()
    data["points"]["enabled"] = True
    chat_bot.save(data)
    chat_bot.add_points("twitch:fern", amount, "Fern")


def test_a_points_command_that_cannot_run_gives_the_points_back(api, said, monkeypatch):
    _points(monkeypatch, 3000)
    _sprout([{"kind": "sound", "sound": "No Such Sound"}], [{**COMMAND, "cost": 2500}])
    assert sprouts.heard_line(_line("!flash"))
    _idle()
    assert chat_bot.points_of("twitch:fern") == 3000 and "points are back" in said[0][0]
    row = chat_bot._ledger()["viewers"]["twitch:fern"]
    assert row["earned"] == 3000  # given back, not earned again


def test_a_points_command_that_runs_keeps_them_and_says_so_once(api, said, monkeypatch):
    _points(monkeypatch, 3000)
    _sprout([SAY], [{**COMMAND, "cost": 2500}])
    sprouts.heard_line(_line("!flash"))
    _idle()
    assert chat_bot.points_of("twitch:fern") == 500 and said == [("Fern did it", ["twitch"])]
    sprouts.heard_line(_line("!flash"))  # the viewer's wait: quiet, nothing taken
    assert chat_bot.points_of("twitch:fern") == 500 and len(said) == 1


def test_too_few_points_says_the_price(api, said, monkeypatch):
    _points(monkeypatch, 10)
    _sprout([SAY], [{**COMMAND, "cost": 2500}])
    sprouts.heard_line(_line("!flash"))
    assert not sprouts.RUNNING and "costs 2,500" in said[0][0]


def test_mods_only_and_its_own_line(api, said):
    _sprout([{"kind": "say", "words": "!flash"}], [{**COMMAND, "who": "moderators"}], viewer_wait_s=0)
    sprouts.heard_line(_line("!flash"))
    assert not said
    sprouts.heard_line(_line("!flash", badges=("moderator",)))
    _idle()
    assert len(said) == 1
    sprouts.heard_line(_line("!flash", user="me", badges=("broadcaster",)))  # what it said, coming back from chat
    assert len(said) == 1 and not sprouts.RUNNING


def test_the_chat_bot_knows_the_word(api):
    s = _sprout([SAY], [COMMAND])
    assert chat_bot.plugin_words()["flash"] == "Sprouts" and "flash" in chat_bot.commands_for("twitch")
    assert chat_bot.wanted()
    assert "already" in sprouts.why_not({**s, "id": "other"}) and not sprouts.why_not(s)
    sprouts.save({**s, "on": False})
    assert "flash" not in chat_bot.plugin_words() and not sprouts.heard_line(_line("!flash"))


def test_what_a_viewer_typed_is_not_a_fill_in(api, said):
    _sprout([{"kind": "say", "words": "{user}: {message} {amount}"}], [{"kind": "money", "platform": "twitch"}])
    sprouts.heard_event(StreamEvent("cheer", "twitch", "Fern", "1", 500, text="hi {followers} {user}"))
    _idle()
    assert said[0][0] == "Fern: hi {followers} {user} 500"


@pytest.mark.parametrize(("when", "event", "starts"), [
    ({"kind": "money", "platform": "youtube", "least": 5, "most": 10}, ("cheer", "youtube", 5), True),
    ({"kind": "money", "platform": "youtube", "least": 5, "most": 10}, ("cheer", "youtube", 11), False),
    ({"kind": "money", "platform": "twitch"}, ("cheer", "tiktok", 5), False),
    ({"kind": "gift", "gift": "Galaxy"}, ("cheer", "tiktok", 5, "Galaxy ×2"), True),
    ({"kind": "gift", "gift": "Galaxy"}, ("cheer", "tiktok", 5, "Rose ×2"), False),
    ({"kind": "gift", "least": 100}, ("cheer", "tiktok", 5, "Rose ×5"), False),
    ({"kind": "follow", "places": ["kick"]}, ("follow", "kick", 0), True),
    ({"kind": "follow", "places": ["kick"]}, ("follow", "twitch", 0), False),
    ({"kind": "sub", "what": "gift", "least": 5}, ("gift", "twitch", 5), True),
    ({"kind": "sub", "what": "gift", "least": 5}, ("sub", "twitch", 0), False),
    ({"kind": "raid", "least": 10}, ("raid", "twitch", 9), False),
    ({"kind": "hype"}, ("hype", "twitch", 1), True),
    ({"kind": "ad"}, ("ad", "twitch", 60), True),
])
def test_stream_events_start_the_right_ones(api, when, event, starts):
    _sprout([{"kind": "wait", "seconds": 600}], [when])
    kind, platform, amount, *gift = event
    sprouts.heard_event(StreamEvent(kind, platform, "Fern", "1", amount, reward="".join(gift)))
    assert bool(sprouts.RUNNING) is starts
    sprouts.stop()
    _idle()
    sprouts.heard_event(StreamEvent(kind, platform, "Moss", "2", amount, reward="".join(gift), test=True))
    assert not sprouts.RUNNING  # Simulate starts none


class _Link:
    def __init__(self, no_refunds=False):
        self.no_refunds, self.done_with = no_refunds, []

    def matches(self, event):
        return event.kind == "redeem" and event.reward_id == "r1"

    def admit(self, _event, _group):
        return ""

    def done(self, _event, ran):
        self.done_with.append(ran)

    def set_on(self, _on):
        return False

    def forget(self):
        pass


@pytest.mark.parametrize(("do", "kept"), [([SAY], True), ([{"kind": "sound", "sound": "No Such Sound"}], False),
                                          ([{"kind": "wait", "seconds": 0.1}], False)])
def test_a_reward_is_kept_or_given_back_once(api, said, do, kept):
    s = _sprout(do, [{"kind": "reward", "reward": "r1"}])
    link = _Link()
    for old in sprouts._LINKS.values():
        old.forget()
    sprouts._LINKS.clear()
    sprouts._LINKS[(s["id"], "twitch", "r1")] = link
    sprouts.heard_event(StreamEvent("redeem", "twitch", "Fern", "1", 500, reward="Flash", reward_id="r1", ref="x"))
    _idle()
    assert link.done_with == [kept]
    sprouts.heard_event(StreamEvent("redeem", "twitch", "Fern", "1", 500, reward="Flash", reward_id="r1", ref="y"))
    assert link.done_with == [kept, False]  # too soon: given back
    _idle()


def test_a_missing_plugin_is_skipped_and_named(api, said):
    spin = {"kind": "spin", "on": "Cam"}
    assert sprouts.needs(sprouts.clean_step(spin)) in ("", "Barrel Roll", "Barrel roll")
    sprouts.offer(sprouts.Run(_sprout([{"kind": "punishment", "name": "Pushups"}, SAY]), "follow",
                              sprouts.Who("twitch", "Fern", place="twitch")))
    _idle()
    assert said and said[-1][0] == "Fern did it"


def test_one_of_my_alerts_is_played_with_the_viewers_name(api, monkeypatch):
    asked = []
    monkeypatch.setattr(sprouts, "_do", lambda name, data: asked.append((name, data)))
    sprouts.offer(sprouts.Run(_sprout([{"kind": "alert", "alert": "Hype Time"}]), "follow",
                              sprouts.Who("twitch", "Fern", text="hi", place="twitch")))
    _idle()
    assert asked == [("alerts.play", {"name": "Hype Time", "viewer": "Fern", "text": "hi"})]


def _stream(monkeypatch, since, places=frozenset({"twitch"}), record=None):
    monkeypatch.setattr(plugin_hooks, "output_since", {"stream": since, "record": record}.get)
    monkeypatch.setattr(chat_extras, "live_places", lambda: set(places))


def _started(monkeypatch):
    out = []
    monkeypatch.setattr(sprouts, "_go", lambda run: out.append(run.sprout["name"]))
    return out


def test_live_offline_recording_and_every(api, monkeypatch):
    out = _started(monkeypatch)
    for name, when in (("live", {"kind": "live"}), ("kick live", {"kind": "live", "places": ["kick"]}),
                       ("off", {"kind": "offline"}), ("rec", {"kind": "record"}),
                       ("rec end", {"kind": "record", "state": "stops"}), ("every", {"kind": "every", "minutes": 5})):
        sprouts.save({"name": name, "when": [when], "do": [SAY]})
    _stream(monkeypatch, None)
    sprouts.tick(0)
    assert out == []
    _stream(monkeypatch, 5.0, places=())
    sprouts.tick(5)  # Twitch's hidden bandwidth test is no stream
    assert out == []
    _stream(monkeypatch, 5.0)
    sprouts.tick(6)
    sprouts.tick(7)
    assert out == ["live"]
    _stream(monkeypatch, 5.0, places=("twitch", "kick"), record=8.0)
    sprouts.tick(8)
    assert out == ["live", "kick live", "rec"]
    sprouts.tick(306)
    sprouts.tick(307)
    assert out[3:] == ["every"]
    _stream(monkeypatch, None)
    sprouts.tick(400)
    sprouts.tick(900)
    assert out[4:] == ["off", "rec end"]


def test_a_bloom_starts_one_and_never_itself(api, monkeypatch):
    sprouts.save({"name": "brb", "when": [{"kind": "bloom", "bloom": "BRB"}],
                  "do": [{"kind": "bloom", "bloom": "Chatting"}]})
    sprouts.save({"name": "back", "when": [{"kind": "bloom", "bloom": "Chatting"}],
                  "do": [{"kind": "bloom", "bloom": "BRB"}]})
    _stream(monkeypatch, None)
    sprouts.tick()
    api.run("bloom.show", {"bloom": "BRB"})
    starts = []
    real = sprouts._go
    monkeypatch.setattr(sprouts, "_go", lambda run: (starts.append(run.sprout["name"]), real(run)))
    for _ in range(8):
        sprouts.tick()
        _idle()
    assert starts == ["brb", "back"]  # and there it ends


def test_an_ad_break_ends(api, monkeypatch):
    out = _started(monkeypatch)
    sprouts.save({"name": "ads over", "when": [{"kind": "ad", "state": "ends"}], "do": [SAY]})
    _stream(monkeypatch, None)
    sprouts.heard_event(StreamEvent("ad", "twitch", amount=60))
    sprouts.tick()
    assert out == []
    sprouts.tick(time.monotonic() + 61)
    sprouts.tick(time.monotonic() + 62)
    assert out == ["ads over"]


def test_a_first_time_chatter_with_the_hello_off(api, monkeypatch):
    out = _started(monkeypatch)
    sprouts.save({"name": "hi", "when": [{"kind": "first"}], "do": [SAY]})
    _stream(monkeypatch, 1.0)
    monkeypatch.setattr(chat_bot, "_viewers_live", lambda: True)
    for _ in range(2):
        chat_bot._first_time(_line("hello", user="Newbie", badges=("first",)))
    assert out == ["hi"]


def test_try_it_says_nothing_in_chat(api, said):
    sprouts.try_it({"name": "x", "do": [SAY, {"kind": "mute", "sound": "Mic", "for_s": 0.5}]})
    _until(lambda: _muted(api))
    assert sprouts.state()["running"][0]["skipped"] == [0]
    _idle()
    assert not said and not _muted(api)


def test_only_the_streamer_or_a_mod_can_go_live(api, monkeypatch):
    done = []
    monkeypatch.setattr(sprouts, "_do", lambda name, _data: done.append(name))
    s = _sprout([{"kind": "live"}])
    sprouts.offer(sprouts.Run(s, "gift", sprouts.Who("tiktok", "x"), paid=True))
    _idle()
    assert done == []
    sprouts.offer(sprouts.Run(s, "command", sprouts.Who("twitch", "m", mod=True)))
    sprouts._next()
    _until(lambda: done == ["stream.start"])


def test_deleting_one_stops_it_and_empties_its_line(api):
    s = _sprout([{"kind": "wait", "seconds": 600}], viewer_wait_s=0)
    back = []
    for n in range(3):
        sprouts.offer(sprouts.Run(s, "command", sprouts.Who("twitch", f"v{n}"), refund=back.append))
    sprouts.delete(s["id"])
    _idle()
    assert not sprouts.WAITING and sorted(back) == [False, False, True] and sprouts.all_sprouts() == []


def test_apps_can_list_start_and_stop_one(api):
    s = _sprout([{"kind": "wait", "seconds": 600}])
    assert api.run("sprouts.run", {"sprout": "Flash Bang"})["running"][0]["sprout"] == s["id"]
    assert api.run("sprouts.list", {})["sprouts"] == [{"id": s["id"], "name": "Flash Bang", "on": True}]
    assert api.run("sprouts.stop", {}) == {"stopped": 1}
    with pytest.raises(Exception, match="No Sprout called"):
        api.run("sprouts.run", {"sprout": "nope"})


def test_an_exercise_is_put_on_the_owed_list(api, monkeypatch):
    from sprigcast.store import punishments

    monkeypatch.setattr(punishments, "_settings", lambda _api: {"exercises": "Pushups | 10 | 1000"})
    monkeypatch.setattr(punishments, "start_next", lambda *_a: True)
    monkeypatch.setattr(punishments.TRACK, "save", lambda: None)
    monkeypatch.setattr(punishments.TRACK, "owed", [])
    monkeypatch.setattr(punishments.TRACK, "used", 0)
    assert punishments._add(api, {"name": "pushups", "viewer": "Fern"})["owed"] == [
        {"name": "Pushups", "reps": 10, "viewer": "Fern"}]


def test_the_bloom_on_air_finds_the_item_there_or_in_a_sprig_it_shows(api):
    """Alder, build 7: a Show / Hide Sprig step left on The Bloom on Air never ran ("bloom is missing")."""
    from sprigcast.core.scene import Scene, SceneItem, SourceConfig

    assert sprouts._leaf_key({"item": "alert", "in": ""}) == ("leaf", "alert", "bloom", "chat-h")
    assert sprouts._leaf_key({"item": "Cam", "in": ""}) == ("leaf", "Cam", "bloom", "chat-h")  # by its name too
    api.col.sources += [SourceConfig(id="logo", kind="color", name="Logo"),
                        SourceConfig(id="deco-h", kind="scene", name="Deco", settings={"scene": "p-deco"})]
    api.col.scenes.append(Scene(id="p-deco", name="Deco", canvas="horizontal", kind="part",
                                items=[SceneItem(source="logo")]))
    next(s for s in api.col.scenes if s.id == "p-frame").items.append(SceneItem(source="deco-h"))
    assert sprouts._leaf_key({"item": "logo", "in": ""}) == ("leaf", "logo", "sprig", "p-deco")  # a sprig in a sprig
    s = _sprout([{"kind": "leaf", "item": "alert", "show": False, "for_s": 0.3}])
    sprouts.offer(sprouts.Run(s, "follow"))
    alert = next(i for i in api.col.scenes[0].items if i.source == "alert")
    _until(lambda: not alert.visible)
    _idle()
    assert alert.visible


def test_every_few_minutes_follows_a_changed_time(monkeypatch):
    from sprigcast import plugin_hooks

    monkeypatch.setattr(plugin_hooks, "live_for_viewers", lambda: 1.0)
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch"})
    ran = []
    monkeypatch.setattr(sprouts, "offer", lambda run: ran.append(run.kind) or "")
    s = sprouts.clean({"when": [{"kind": "every", "minutes": 60}], "do": [SAY]})
    monkeypatch.setitem(sprouts._DATA, "sprouts", [s])
    sprouts.tick(1000.0)
    s["when"][0]["minutes"] = 5
    sprouts.tick(1001.0)
    sprouts.tick(1200.0)
    assert not ran
    sprouts.tick(1302.0)
    assert ran == ["every"], "it kept to the hour it had before"
    s["on"] = False
    sprouts.tick(1303.0)
    s["on"] = True
    sprouts.tick(9000.0)
    assert ran == ["every"], "turned on again, it waits its time first"


def test_a_texts_own_words_come_back(api):
    api.col.sources.append(SourceConfig(id="words", kind="text", name="Words", settings={"text": "Mine"}))
    run = sprouts.Run(_sprout([]), "follow")
    sprouts._change(run, ("words", "Words"), "Theirs", 0.1)
    assert sprouts._read(api, ("words", "Words")) == "Theirs"
    run.sleep(0.3)
    assert sprouts._read(api, ("words", "Words")) == "Mine"
