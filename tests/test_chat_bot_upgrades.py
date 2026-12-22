"""The Chat Bot upgrades (user approved all ten, 2026-12-16): Works In and {bloom}, Also Does lists, smart timers,
Test Chat, typo help, regulars' streaks, one raffle and quote book across places, command stats."""

from __future__ import annotations

import pytest

import sprigcast.chat_actions  # noqa: F401 - registers the real runners now, so a test's patched runner isn't overwritten when chat_bot imports it on first use
from sprigcast import chat_bot, chat_extras, plugin_hooks
from sprigcast.chat import ChatMessage


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": lines.append(text))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="": lines.append(text))
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))
    return lines


@pytest.fixture
def on_air(monkeypatch):
    blooms = [("b1", "Gameplay")]
    monkeypatch.setattr(chat_extras, "blooms_on_air", lambda: list(blooms))
    return blooms


@pytest.fixture
def live(monkeypatch):
    state = {"stream": 1.0, "record": None}
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: state.get(what))
    monkeypatch.setattr(chat_bot, "bot_names", lambda: set())
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "me")
    return state


def msg(text, user="Fern", user_id="u1", platform="twitch", badges=()):
    return ChatMessage(platform=platform, user=user, text=text, user_id=user_id, badges=tuple(badges))


def setup(commands=(), timed=(), **top):
    data = chat_bot.defaults()
    data["commands"] = [{"cooldown_s": 0, "viewer_cooldown_s": 0, **c} for c in commands]
    data["timed"]["items"] = list(timed)
    data.update(top)
    return chat_bot.save(data, taken={})


def test_bloom_recording_and_platform_fill_ins(sent, on_air, live):
    live["record"] = 5.0
    setup([{"name": "where", "reply": "{bloom} rec {recording} on {platform}", "places": ["kick"]}])
    chat_bot.heard(msg("!where", platform="kick"), taken={})
    assert sent == ["Gameplay rec yes on Kick"]


def test_works_in_only_answers_in_its_blooms(sent, on_air):
    setup([{"name": "rank", "reply": "Gold", "blooms": ["Gameplay"]}, {"name": "song", "reply": "Rain",
                                                                         "blooms": ["Just Chatting"]}])
    chat_bot.heard(msg("!rank"), taken={})
    chat_bot.heard(msg("!song"), taken={})
    assert sent == ["Gold"]


def test_also_does_runs_each_with_its_own_level_and_cooldown(sent, monkeypatch, on_air):
    ran = []
    monkeypatch.setitem(chat_bot.ACTION_RUNNERS, "sound", lambda m, a, target="": ran.append(("sound", target)))
    monkeypatch.setitem(chat_bot.ACTION_RUNNERS, "bloom", lambda m, a, target="": ran.append(("bloom", target)))
    monkeypatch.setitem(chat_bot.ACTION_RUNNERS, "clip", lambda m, a: ran.append(("clip", "")))
    import sys
    monkeypatch.setitem(sys.modules, "sprigcast.chat_actions", type(sys)("stub"))
    setup([{"name": "hype", "reply": "HYPE", "also": [
        {"kind": "sound", "target": "Airhorn", "cooldown_s": 60},
        {"kind": "bloom", "target": "Hype Cam"},  # Mods only by default
        {"kind": "clip"}]}])
    chat_bot.heard(msg("!hype"), now=0.0, taken={})
    assert ran == [("sound", "Airhorn"), ("clip", "")] and sent == ["HYPE"]
    chat_bot.heard(msg("!hype", user_id="u2"), now=10.0, taken={})  # the sound waits its minute
    assert ran[2:] == [("clip", "")]
    chat_bot.heard(msg("!hype", badges=("moderator",)), now=11.0, taken={})
    assert ran[3:] == [("sound", "Airhorn"), ("bloom", "Hype Cam"), ("clip", "")]


def test_go_back_after_is_kept_and_holds_the_cooldown():
    data = setup([{"name": "tour", "reply": "Touring!", "also": [
        {"kind": "bloom", "target": "Tour", "back_s": 45, "who": "everyone"},
        {"kind": "sound", "target": "Airhorn", "back_s": 9}]}])  # a sound has no going back
    bloom, sound = data["commands"][0]["also"]
    assert bloom["back_s"] == 45 and bloom["cooldown_s"] == 45 and "back_s" not in sound
    assert chat_bot.does_words([bloom]) == ["Switches to the Tour bloom, back after 45 s"]


def test_an_old_single_action_is_read_as_one_also():
    data = setup([{"name": "so", "reply": "go see {target}", "action": "shoutout"}])
    command = data["commands"][0]
    assert command["also"] == [{"kind": "shoutout", "target": "", "cooldown_s": 0, "who": "everyone"}]
    assert command["action"] == "shoutout"
    with pytest.raises(ValueError, match="needs something"):
        setup([{"name": "x", "reply": "x", "also": [{"kind": "sound"}]}])


def test_smart_timers_skip_breaks_repeats_and_what_a_command_just_said(sent, on_air, live, monkeypatch):
    monkeypatch.setattr(chat_bot.random, "shuffle", lambda bag: None)
    data = setup([{"name": "discord", "reply": "Join the Discord!"}],
                 [{"id": "a", "text": "Join the Discord!"}, {"id": "b", "text": "Stay hydrated"}])
    data["timed"].update(min_lines=0, every_min=1)
    chat_bot.save(data, taken={})
    chat_bot.timed(now=0.0)  # went live: the first wait starts
    chat_bot.heard(msg("!discord"), now=50.0, taken={})
    sent.clear()
    chat_bot.timed(now=61.0)
    assert sent == ["Stay hydrated"]  # "a" skipped: !discord said it 11 s ago
    on_air[:] = [("b9", "BRB")]
    chat_bot.timed(now=200.0)
    assert sent == ["Stay hydrated"]  # paused on the break bloom
    on_air[:] = [("b1", "Gameplay")]
    chat_bot.timed(now=400.0)
    assert sent[-1] == "Join the Discord!"
    chat_bot.timed(now=500.0)
    chat_bot.timed(now=600.0)
    assert sent[-1] != sent[-2]  # never twice in a row, even across rounds


def test_test_chat_answers_without_sending_or_changing_anything(sent, on_air, monkeypatch):
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    setup([{"name": "join", "reply": "{user} is in ({join})"}, {"name": "secret", "reply": "shh",
                                                                 "who": "moderators"},
           {"name": "hype", "reply": "HYPE", "also": [{"kind": "clip"}]}])
    assert chat_bot.try_line("!join", user="Ivy") == {"reply": "Ivy is in (1)", "does": [], "why": ""}
    assert chat_extras.STREAM.entries == {}
    assert chat_bot.try_line("!secret")["why"] == "Only Moderators can use !secret."
    assert chat_bot.try_line("!secret", who="moderators")["reply"] == "shh"
    assert chat_bot.try_line("!hype")["does"] == ["Saves a clip"]
    assert chat_bot.try_line("!jion")["reply"] == "Did you mean !join?"
    assert sent == [] and chat_bot.load()["commands"][0]["count"] == 0


def test_typo_help_once_a_minute_per_viewer(sent, on_air):
    setup([{"name": "discord", "reply": "x"}])
    chat_bot.heard(msg("!dicsord"), now=0.0, taken={})
    chat_bot.heard(msg("!discrod"), now=10.0, taken={})
    chat_bot.heard(msg("!zzz"), now=100.0, taken={})  # nothing close
    chat_bot.heard(msg("!catch"), now=200.0, taken={"catch": "Critter Catch"})
    assert sent == ["Did you mean !discord?"]
    setup([{"name": "discord", "reply": "x"}], typo_help=False)
    chat_bot.heard(msg("!discrod", user_id="u9"), now=300.0, taken={})
    assert sent == ["Did you mean !discord?"]


def test_regulars_get_a_welcome_back_after_three_streams_in_a_row(sent, live):
    setup()
    for stream in range(1, 5):
        live["stream"] = float(stream)
        chat_bot._new_stream_check() and chat_extras.went_live()
        chat_bot._welcome_back(msg("hi"))
        chat_bot._welcome_back(msg("again"))  # only the first line of a stream counts
    assert sent == ["Welcome back Fern, 3 streams in a row! 🔥", "Welcome back Fern, 4 streams in a row! 🔥"]
    live["stream"] = 6.0
    chat_extras.went_live()
    chat_extras.went_live()  # missed a stream
    chat_bot._new_stream_check()
    chat_bot._welcome_back(msg("hi"))
    assert len(sent) == 2 and chat_extras.streak_of("twitch:u1") == 1


def test_a_bandwidth_test_stream_isnt_a_stream(sent, live, monkeypatch):
    """(Dew, build 21) a hidden Twitch bandwidth test bumped the stream count: only a stream viewers see counts."""
    from types import SimpleNamespace

    setup()
    assert chat_extras.test_only(SimpleNamespace(service="twitch", bandwidth_test=True))
    assert not chat_extras.test_only(SimpleNamespace(service="twitch", bandwidth_test=False))
    monkeypatch.setattr(chat_extras, "live_places", lambda: set())  # only the test stream is going
    live["stream"] = 1.0
    assert not chat_bot._new_stream_check() and not chat_bot._viewers_live()
    chat_bot._welcome_back(msg("hi"))
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch"})  # a real place joined
    assert chat_bot._new_stream_check() and chat_bot._viewers_live()
    assert sent == []


def test_raffle_draws_from_every_place_and_quotes_add_up(sent, monkeypatch):
    added = chat_bot.add_presets(chat_bot.defaults(), ["join", "raffle", "quote", "addquote"])[0]
    for command in added["commands"]:
        command.update(cooldown_s=0, viewer_cooldown_s=0)
    chat_bot.save(added, taken={})
    chat_bot.heard(msg("!raffle open", badges=("moderator",)), taken={})  # !join counts only while one is open
    chat_bot.heard(msg("!join", platform="kick", user="Moss", user_id="k1"), taken={})
    chat_bot.heard(msg("!join", platform="kick", user="Moss", user_id="k1"), taken={})
    assert sent[-1] == "Moss is in the raffle! (1 in so far) 🎟️"
    chat_bot.heard(msg("!raffle", badges=("moderator",)), taken={})
    assert sent[-1] == "And the winner is... Moss on Kick! 🎉"
    chat_bot.heard(msg("!addquote I love sloths", badges=("moderator",)), taken={})
    assert sent[-1] == "Quote #1 added."
    chat_bot.heard(msg("!quote 1"), taken={})
    assert sent[-1].startswith('#1: "I love sloths"')


def test_command_stats_and_turning_off_the_unused(sent, live):
    setup([{"name": "hug", "reply": "hug", "places": ["twitch", "kick"]}, {"name": "lurk", "reply": "bye"}], [{"id": "t1", "text": "hi"}])
    chat_bot.heard(msg("!hug"), taken={})
    chat_bot.heard(msg("!hug", platform="kick"), taken={})
    chat_bot.heard(msg("!hug", platform="kick", user_id="u2"), taken={})
    got = chat_bot.stats()
    assert got["commands"] == {"hug": {"used": 3, "top": "kick"}} and got["never"] == ["lurk"]
    chat_bot.turn_off(got["never"])
    assert [c["enabled"] for c in chat_bot.load()["commands"]] == [True, False]
    chat_extras.went_live()  # a new stream: these become last stream's
    assert chat_bot.stats()["last"]["commands"]["hug"]["used"] == 3
    assert chat_bot.stats()["commands"] == {}


def test_the_phone_lists_runs_and_pauses(sent, on_air, monkeypatch):
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "me" if platform == "twitch" else "")
    setup([{"name": "hug", "reply": "{user} hugs {target}", "group": "Fun"},
           {"name": "ask", "reply": "You asked: {args}", "who": "moderators"},
           {"name": "clip", "reply": "Clipped!", "also": [{"kind": "clip"}], "who": "vips"}],
          [{"id": "t1", "text": "Stay   hydrated"}])
    got = chat_bot.phone_list()
    assert got["commands"][2] == {"name": "!hug", "level": "everyone", "on": True, "about": "{user} hugs {target}",
                                  "group": "Fun", "asks": "user", "places": ["twitch"]}
    assert got["commands"][0]["asks"] == "words" and got["commands"][0]["level"] == "mods"
    assert got["commands"][1]["alsoDoes"] == "Saves a clip" and got["commands"][1]["level"] == "subs"
    assert got["timers"] == [{"id": "t1", "name": "Stay hydrated", "everyMin": 15, "on": True, "places": ["twitch"]}]
    assert got["timersPaused"] is False
    assert chat_bot.phone_run("!hug", "Moss") == {"sent": True}
    assert sent[-1] == "me hugs Moss"
    assert chat_bot.phone_run("nope")["sent"] is False
    assert chat_bot.set_timers_paused(True) is True and chat_bot.phone_list()["timersPaused"] is True


def test_timed_messages_go_only_where_you_are_live(sent, on_air, live, monkeypatch, caplog):
    """(Dew 2026-12-16, build 16) Kick refused a timed message while the stream went to Twitch and YouTube."""
    places = []
    monkeypatch.setattr(chat_bot, "say", lambda text, p=("twitch",), as_bot=True, what="": places.append(tuple(p)))
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch", "youtube"})
    data = setup(timed=[{"id": "t1", "text": "hi", "places": ["twitch", "youtube", "kick"]}])
    data["timed"].update(min_lines=0, every_min=1)
    chat_bot.save(data, taken={})
    chat_bot.timed(now=0.0)
    with caplog.at_level("INFO"):
        chat_bot.timed(now=61.0)
    assert places == [("twitch",), ("youtube",)]
    assert "not sent on kick (not live there)" in caplog.text
    monkeypatch.setattr(chat_extras, "live_places", lambda: None)  # can't tell: as before
    places.clear()
    chat_bot.timed(now=200.0)
    assert places == [("twitch",), ("youtube",), ("kick",)]


def test_points_follow_the_account_signed_in_on_each_place(tmp_path, monkeypatch):
    """(user 2026-12-16) Points belong to the account: signed out = they wait, another account has its own,
    signing back in brings them back. Points from before accounts go to whoever is signed in now (a copy kept)."""
    import json

    path = tmp_path / "chat-bot-points.json"
    path.write_text(json.dumps({"month": "", "viewers": {
        "twitch:v1": {"name": "Fern", "points": 50, "earned": 50, "month": 50},
        "kick:k1": {"name": "Moss", "points": 7, "earned": 7, "month": 7}}}), encoding="utf-8")
    monkeypatch.setattr(chat_bot, "_ledger_path", lambda: path)
    who = {"twitch": "suraruisuh", "kick": "", "youtube": ""}
    monkeypatch.setattr(chat_bot, "_signed_in", lambda platform: who[platform])
    monkeypatch.setattr(chat_bot, "_legacy_twitch_owner", lambda: "suraruisuh")  # made the rewards
    who["twitch"] = "otheraccount"  # signed in as someone else when the points move: they still go to suraruisuh
    assert chat_bot.points_of("twitch:v1") == 0
    who["twitch"] = "suraruisuh"
    chat_bot._OWNERS["at"] = -1e9
    assert chat_bot.points_of("twitch:v1") == 50
    assert chat_bot.points_of("kick:k1") == 0  # nobody signed in on Kick: Moss's points wait
    assert (tmp_path / "chat-bot-points.before-accounts.json").exists()
    assert chat_bot.add_points("kick:k1", 5) == 0  # and none are earned there meanwhile
    who["twitch"] = "otheraccount"
    chat_bot._OWNERS["at"] = -1e9
    assert chat_bot.points_of("twitch:v1") == 0
    chat_bot.add_points("twitch:v1", 3, "Fern")
    who["twitch"], who["kick"] = "suraruisuh", "surakick"
    chat_bot._OWNERS["at"] = -1e9
    assert chat_bot.points_of("twitch:v1") == 50 and chat_bot.points_of("kick:k1") == 7
    chat_bot.save_points()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["accounts"]["twitch:otheraccount"]["twitch:v1"]["points"] == 3
    assert saved["accounts"]["twitch:suraruisuh"]["twitch:v1"]["points"] == 50
    assert saved["accounts"]["kick:surakick"]["kick:k1"]["points"] == 7 and "viewers" not in saved


def test_old_twitch_points_go_to_whoever_made_the_rewards(tmp_path, monkeypatch):
    import json

    from sprigcast import community

    (tmp_path / "reward-ids.json").write_text(json.dumps({"SuraRuisuh": {"a": {}, "b": {}}, "other": {"c": {}}}))
    monkeypatch.setattr(community, "data_file", lambda name: tmp_path / name)
    monkeypatch.delattr(community, "legacy_owner", raising=False)
    assert chat_bot._legacy_twitch_owner() == "suraruisuh"


def test_test_chat_never_reads_the_window_from_its_helper(monkeypatch):
    """Dew, build 16: the first Test Chat held the window 1.7 s. Values read on the window are handed in."""
    from sprigcast import chat_extras, community

    def no_window():
        raise AssertionError("Test Chat read the window from a helper thread")

    monkeypatch.setattr(community, "window_api", no_window)
    data, _ = chat_bot.add_presets(chat_bot.defaults(), ["join"])
    chat_bot.save(data, taken={})
    assert chat_bot.try_line("!join", user="Ivy", taken={}, on_air=[])["reply"].startswith("Ivy is in")
    assert chat_bot._TRYING.taken is None and chat_extras._GIVEN.on_air is None


def test_deaths_reads_the_death_count_plugin(monkeypatch):
    """The ready-made !deaths said how often !deaths was used (Mike's guide, build 16): now the plugin's number."""
    from types import SimpleNamespace

    from sprigcast import community

    counter = SimpleNamespace(kind="death_count", settings={"count": 1234})
    monkeypatch.setattr(community, "window_api", lambda: SimpleNamespace(col=SimpleNamespace(sources=[counter])))
    data, _ = chat_bot.add_presets(chat_bot.defaults(), ["deaths"])
    chat_bot.save(data, taken={})
    assert chat_bot.try_line("!deaths", deaths=chat_bot.deaths_now())["reply"] == "Deaths this game: 1,234 💀"
    monkeypatch.setattr(community, "window_api", lambda: SimpleNamespace(col=SimpleNamespace(sources=[])))
    assert chat_bot.deaths_now() == "0"
    # a !deaths saved before keeps working, now with the plugin's number
    old = dict(chat_bot.load()["commands"][0], reply="Deaths this game: {count} 💀")
    assert chat_bot._command(old)["reply"] == "Deaths this game: {deaths} 💀"


def test_a_place_refusing_a_line_shows_on_its_row_until_one_goes(monkeypatch, caplog):
    """Dew 2026-12-18: Kick refused 8 lines over a week and the streamer was never told; "sent" was logged first."""
    import logging

    from sprigcast.chat import moderation

    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "me")
    refuse = [True]

    def say(platform, channel, text, as_bot=False):
        if refuse[0]:
            raise moderation.ModerationError("Kick said 400: Bad Request (code: NO_LINKS_ERROR).")

    monkeypatch.setattr(moderation, "say", say)
    setup([{"name": "discord", "reply": "Join us!"}], [{"id": "t1", "text": "Stay hydrated", "places": ["kick"]}])
    with caplog.at_level(logging.INFO, logger=chat_bot.log.name):
        chat_bot._send_now("Stay hydrated", ("kick",), what="timer:t1")
    assert "line sent" not in caplog.text
    why = "it doesn't take links from the bot here. Make the bot a moderator, or give it its own wording without the link."
    assert chat_bot.refusals() == {"timer:t1": {"kick": why}}
    assert chat_bot.phone_list()["timers"][0]["refused"] == {"kick": why}
    assert "refused" not in chat_bot.phone_list()["commands"][0]
    refuse[0] = False
    with caplog.at_level(logging.INFO, logger=chat_bot.log.name):
        chat_bot._send_now("Stay hydrated", ("kick",), what="timer:t1")
    assert "chat bot: line sent on kick" in caplog.text and chat_bot.refusals() == {}


def test_a_custom_place_on_a_chat_places_own_server_counts_as_that_place():
    """(Maple, Mac 24/7) YouTube sent as Custom RTMP to rtmp://a.rtmp.youtube.com/live2: timed messages skipped it."""
    from types import SimpleNamespace as P

    assert chat_extras.place_of(P(service="custom", server="rtmp://a.rtmp.youtube.com/live2")) == "youtube"
    assert chat_extras.place_of(P(service="custom", server="rtmps://live.twitch.tv/app")) == "twitch"
    assert chat_extras.place_of(P(service="custom", server="rtmps://x.global-contribute.live-video.net/app")) == "custom"
    assert chat_extras.place_of(P(service="custom", server="rtmp://notyoutube.com.evil.example/live")) == "custom"
    assert chat_extras.place_of(P(service="kick", server="")) == "kick"


def test_ready_made_samples_change_nothing(monkeypatch):
    """Dew, 0.7 test build 1: opening Ready-Made saved a real quote from the !addquote sample. A preview never
    saves a quote, joins, or draws or closes a raffle."""
    from sprigcast import chat_bot, chat_extras
    from sprigcast.chat import ChatMessage

    def refuse(*a, **k):
        raise AssertionError("a preview changed something")

    for name in ("add_quote", "join", "draw"):
        monkeypatch.setattr(chat_extras, name, refuse)
    message = ChatMessage(platform="twitch", user="Moplet", text="!x Fern")
    for name, reply, *_ in chat_bot.PRESETS:
        chat_bot.dry_fill(reply, message, ["Fern"], 1, name)
    assert set(chat_bot.PRESET_NOTES) <= {p[0] for p in chat_bot.PRESETS}
    assert "!raffle open" in chat_bot.PRESET_NOTES["join"]
    # Dew, 0.7 build 2: the sample's "Fern" isn't a quote number
    assert chat_bot.dry_fill("{subquote}", message, ["Fern"], 1, "subquote") == "Quote #12 deleted."
    assert chat_bot.dry_fill("{editquote}", message, ["#7", "new"], 1, "editquote") == "Quote #7 changed."
