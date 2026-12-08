"""The chat bot (sprigcast/chat_bot.py): custom commands, moderators' !addcom, timed messages only while live,
the bot account's lines, and bringing timed messages in from StreamBridge."""

from __future__ import annotations

import json

import pytest

from sprigcast import chat_bot, community, plugin_hooks
from sprigcast.chat import ChatMessage


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True:
                        lines.append((text, tuple(places))))
    return lines


def msg(text, user="Fern", badges=(), platform="twitch", user_id="u1"):
    return ChatMessage(platform=platform, user=user, text=text, badges=tuple(badges), user_id=user_id)


def setup(commands=(), **timed):
    data = chat_bot.defaults()
    data["commands"] = list(commands)
    data["timed"].update(timed)
    return chat_bot.save(data, taken={})


def test_a_command_answers_with_its_fill_ins_and_counts(sent, monkeypatch):
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "mychannel")
    setup([{"name": "!Hug", "aliases": ["cuddle"], "reply": "{user} hugs {target} ({count} hugs in {channel})"}])
    assert chat_bot.heard(msg("!hug @Moss"), now=100.0, taken={}) == "Fern hugs Moss (1 hugs in mychannel)"
    assert chat_bot.heard(msg("!cuddle", user="Ivy", user_id="u2"), now=200.0, taken={}) \
        == "Ivy hugs Ivy (2 hugs in mychannel)"
    assert [s[1] for s in sent] == [("twitch",), ("twitch",)]
    assert chat_bot.load()["commands"][0]["count"] == 2


def test_cooldowns_hold_back_viewers_but_not_moderators(sent):
    setup([{"name": "lurk", "reply": "bye", "cooldown_s": 30, "viewer_cooldown_s": 5}])
    assert chat_bot.heard(msg("!lurk"), now=0.0, taken={}) == "bye"
    assert chat_bot.heard(msg("!lurk", user="Ivy", user_id="u2"), now=10.0, taken={}) == ""  # the whole-chat wait
    assert chat_bot.heard(msg("!lurk", badges=("moderator",), user_id="m"), now=11.0, taken={}) == "bye"
    assert chat_bot.heard(msg("!lurk", user="Ivy", user_id="u2"), now=50.0, taken={}) == "bye"


def test_who_may_use_it_and_where_it_answers(sent):
    setup([{"name": "secret", "reply": "shh", "who": "subscribers", "places": ["kick"], "cooldown_s": 0,
            "viewer_cooldown_s": 0}])
    assert chat_bot.heard(msg("!secret", platform="kick"), taken={}) == ""
    assert chat_bot.heard(msg("!secret", platform="kick", badges=("subscriber",)), taken={}) == "shh"
    assert chat_bot.heard(msg("!secret", badges=("subscriber",)), taken={}) == ""  # not a Twitch command
    assert sent == [("shh", ("kick",))]


def test_a_plugins_own_command_wins(sent):
    with pytest.raises(ValueError, match="Critter Catch"):
        chat_bot.save({"commands": [{"name": "catch", "reply": "x"}]}, taken={"catch": "Critter Catch"})
    setup([{"name": "tts", "reply": "custom"}])
    assert chat_bot.heard(msg("!tts hello"), taken={"tts": "Text to Speech"}) == ""


def test_saving_refuses_a_name_used_twice_or_a_bad_one():
    with pytest.raises(ValueError, match="used twice"):
        chat_bot.save({"commands": [{"name": "a", "reply": "x"}, {"name": "b", "aliases": ["a"], "reply": "y"}]},
                      taken={})
    with pytest.raises(ValueError, match="can't be a command"):
        chat_bot.save({"commands": [{"name": "two words", "reply": "x"}]}, taken={})
    with pytest.raises(ValueError, match="needs a reply"):
        chat_bot.save({"commands": [{"name": "empty", "reply": " "}]}, taken={})


def test_where_in_a_line_a_command_counts_like_streamer_bot(sent):
    """User 2026-12-08: commands are set up in the window, as Streamer.bot's (Location: Start, Anywhere, Exact)."""
    setup([{"name": "lurk", "reply": "start", "cooldown_s": 0, "viewer_cooldown_s": 0},
           {"name": "hype", "reply": "anywhere", "location": "anywhere", "cooldown_s": 0, "viewer_cooldown_s": 0},
           {"name": "gg", "reply": "exact", "location": "exact", "cooldown_s": 0, "viewer_cooldown_s": 0}])
    assert chat_bot.heard(msg("!lurk for a bit"), taken={}) == "start"
    assert chat_bot.heard(msg("going to !lurk"), taken={}) == ""
    assert chat_bot.heard(msg("so much !hype in here"), taken={}) == "anywhere"
    assert chat_bot.heard(msg("!GG"), taken={}) == "exact"
    assert chat_bot.heard(msg("!gg everyone"), taken={}) == ""
    assert chat_bot.heard(msg("!addcom !x hi", badges=("moderator",)), taken={}) == ""  # no chat-made commands


def test_a_command_answers_as_the_bot_or_your_own_account(monkeypatch):
    calls = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True: calls.append(as_bot))
    setup([{"name": "a", "reply": "x", "cooldown_s": 0, "viewer_cooldown_s": 0},
           {"name": "b", "reply": "y", "send_as": "main", "cooldown_s": 0, "viewer_cooldown_s": 0}])
    chat_bot.heard(msg("!a"), taken={})
    chat_bot.heard(msg("!b"), taken={})
    assert calls == [True, False]


def test_points_while_live_and_commands_that_cost_them(sent, monkeypatch):
    live = {"since": 0.0}
    monkeypatch.setattr(chat_bot, "_live_since", lambda: live["since"])
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    data = chat_bot.defaults()
    data["points"].update(enabled=True, amount=10, every_min=5, active_min=15, per_message=1)
    data["commands"] = [{"name": "hydrate", "reply": "{user} made me drink!", "cost": 25, "cooldown_s": 0,
                         "viewer_cooldown_s": 0}]
    chat_bot.save(data, taken={})
    fern, moss = msg("hi", user="Fern", user_id="f"), msg("hello", user="Moss", user_id="m", platform="kick")
    chat_bot._chatted(fern, 0.0)
    chat_bot._chatted(moss, 0.0)
    chat_bot._earn(0.0)  # the first look starts the 5 minutes
    chat_bot._earn(300.0)
    assert chat_bot.points_of("twitch:f") == 11 and chat_bot.points_of("kick:m") == 11
    chat_bot._earn(1200.0)  # 20 minutes since they chatted: no longer watching
    assert chat_bot.points_of("twitch:f") == 11
    assert "costs 25 Leaves (you have 11)" in chat_bot.heard(msg("!hydrate", user="Fern", user_id="f"), taken={})
    chat_bot.add_points("twitch:f", 20)
    assert chat_bot.heard(msg("!hydrate", user="Fern", user_id="f"), taken={}) == "Fern made me drink!"
    assert chat_bot.points_of("twitch:f") == 6
    assert chat_bot.heard(msg("!points", user="Fern", user_id="f"), taken={}) == "Fern has 6 Leaves (#1 this month)."
    assert chat_bot.heard(msg("!top"), taken={}) == "Top Leaves this month: 1. Fern 31 · 2. Moss 11"  # earned, not spent
    assert [r["name"] for r in chat_bot.leaders("all")] == ["Fern", "Moss"]
    assert chat_bot.heard(msg("!givepoints @moss 5", badges=("moderator",), platform="kick"), taken={}) \
        == "Moss now has 16 Leaves."
    assert chat_bot.heard(msg("!givepoints @Fern 5"), taken={}) == ""  # viewers can't
    live["since"] = None
    chat_bot._chatted(fern, 2000.0)
    assert chat_bot.points_of("twitch:f") == 6  # offline: nothing earned
    chat_bot.reset_points("month")
    assert chat_bot.leaders("month") == [] and chat_bot.points_of("twitch:f") == 6


def test_the_points_words_cant_be_custom_commands():
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    data["commands"] = [{"name": "points", "reply": "x"}]
    with pytest.raises(ValueError, match="points command"):
        chat_bot.save(data, taken={})


def test_timed_messages_only_while_live_after_their_wait_and_enough_chat(sent, monkeypatch):
    live = {"since": None}
    monkeypatch.setattr(chat_bot, "_live_since", lambda: live["since"])
    setup(every_min=10, min_lines=2, shuffle=False,
          items=[{"text": "Drink water", "places": ["twitch", "kick"]}, {"text": "Follow!"}])
    assert chat_bot.timed(0.0) == ""  # offline: nothing
    live["since"] = 0.0
    assert chat_bot.timed(1.0) == ""  # just went live: the wait starts
    assert chat_bot.timed(602.0) == ""  # due, but chat has been quiet
    chat_bot.RUN.lines = 2
    assert chat_bot.timed(603.0) == "Drink water"
    assert sent[-1] == ("Drink water", ("twitch", "kick"))
    chat_bot.RUN.lines = 5
    assert chat_bot.timed(900.0) == ""
    assert chat_bot.timed(1204.0) == "Follow!"
    chat_bot.RUN.lines = 5
    assert chat_bot.timed(1805.0) == "Drink water"  # a new round
    live["since"] = None
    assert chat_bot.timed(9999.0) == "" and chat_bot.RUN.next_at is None


def test_tick_reads_only_new_chat_lines(sent, monkeypatch):
    from sprigcast.chat import feed

    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(feed, "FEED", feed.Feed())
    setup([{"name": "hi", "reply": "hello {user}", "cooldown_s": 0, "viewer_cooldown_s": 0}])
    feed.FEED.push(msg("!hi", user="Before"))
    chat_bot.tick(now=1.0)  # what was said before the bot started isn't answered
    assert sent == []
    feed.FEED.push(msg("!hi", user="After"))
    feed.FEED.push(msg("just chatting"))
    chat_bot.tick(now=2.0)
    assert sent == [("hello After", ("twitch",))]
    assert chat_bot.RUN.lines == 2
    chat_bot.tick(now=3.0)
    assert len(sent) == 1


def test_chat_is_read_for_the_bot_only_when_it_has_something_to_do():
    assert not chat_bot.wanted()
    setup([{"name": "a", "reply": "b"}])
    assert chat_bot.wanted()
    data = chat_bot.load()
    data["enabled"] = False
    chat_bot.save(data, taken={})
    assert not chat_bot.wanted()


def test_plugin_lines_come_from_the_bot_once_it_is_signed_in(monkeypatch):
    from sprigcast.output import twitch_auth

    calls = []
    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "me")
    monkeypatch.setattr(community, "twitch_call", lambda job, *args: calls.append(("own", args)))
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",): calls.append(("bot", (text, places))))
    community.say("Fern won!")
    chat_bot._BOT_TOKENS[0] = {"login": "sprigbot", "user_id": "9", "access_token": "t"}
    community.say("Moss won!")
    assert calls == [("own", ("me", "Fern won!")), ("bot", ("Moss won!", ("twitch",)))]


def test_the_bot_writes_as_itself_in_your_channel(monkeypatch):
    from sprigcast.output import twitch_auth

    posts = []
    chat_bot._BOT_TOKENS[0] = {"login": "sprigbot", "user_id": "9", "access_token": "t", "expires_at": 1e12}
    monkeypatch.setattr(twitch_auth, "_load", lambda: {"login": "me", "user_id": "42"})
    monkeypatch.setattr(twitch_auth, "_post_json",
                        lambda path, body, token, cid: posts.append((path, body)) or {"data": [{"is_sent": True}]})
    chat_bot._bot_send("Me", "hello")
    assert posts == [("/chat/messages", {"broadcaster_id": "42", "sender_id": "9", "message": "hello"})]


def test_streambridge_timed_messages_come_in(tmp_path):
    bridge = {"timedActions": {"definitions": [
        {"id": "tips", "enabled": True, "everyMinutes": 20,
         "selection": {"mode": "shuffle-container", "messages": ["Tip one", "Tip two"]},
         "gates": {"requireLive": True, "activity": {"minimumMessages": 3}},
         "target": {"provider": "chat", "deliveryPlatforms": ["twitch", "tiktok"]}},
        {"id": "off", "enabled": False, "everyMinutes": 1, "selection": {"mode": "fixed"}},
    ]}}
    path = tmp_path / "bridge.local.json"
    path.write_text(json.dumps(bridge), "utf-8")
    data = chat_bot.import_streambridge(path)
    assert [(i["text"], i["places"]) for i in data["timed"]["items"]] == [("Tip one", ["twitch"]),
                                                                          ("Tip two", ["twitch"])]
    assert data["timed"]["every_min"] == 20 and data["timed"]["min_lines"] == 3
    empty = tmp_path / "empty.json"
    empty.write_text("{}", "utf-8")
    with pytest.raises(ValueError):
        chat_bot.import_streambridge(empty)


def test_settings_live_in_their_own_file(tmp_path, monkeypatch):
    path = tmp_path / "plugins-data" / "chat-bot.json"
    monkeypatch.setattr(chat_bot, "_path", lambda: path)
    setup([{"name": "so", "reply": "Go follow {target}!"}])
    chat_bot._DATA.clear()
    assert chat_bot.load()["commands"][0]["reply"] == "Go follow {target}!"
    assert json.loads(path.read_text("utf-8"))["commands"][0]["name"] == "so"


def test_test_command_shows_the_answer_without_sending(sent):
    setup([{"name": "count", "reply": "{user} is number {count}"}])
    assert chat_bot.test_command("!count") == "Moplet is number 1"
    assert sent == [] and chat_bot.load()["commands"][0]["count"] == 0


def test_starting_gives_the_bot_a_say_in_reading_chat(monkeypatch):
    monkeypatch.setattr(chat_bot, "_TIMER", [object()])  # no once-a-second timer here
    chat_bot.start(None)
    setup([{"name": "a", "reply": "b"}])
    assert plugin_hooks.chat_wanted(None)


def test_kick_and_youtube_lines_go_out_as_their_bot_when_signed_in(monkeypatch):
    """User 2026-12-08: bot accounts on Kick and YouTube too; your own account when none is signed in there."""
    from sprigcast.chat import moderation

    said = []
    bots = {"kick": "sprigbot", "youtube": ""}
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: f"{platform}-chan")
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": bots.get(platform, ""))
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text, as_bot=False:
                        said.append((platform, channel, as_bot)))
    chat_bot._send_now("hi", ("kick", "youtube"))
    chat_bot._send_now("hi", ("kick",), as_bot=False)  # a command set to Send As: Main Account
    assert said == [("kick", "kick-chan", True), ("youtube", "youtube-chan", False), ("kick", "kick-chan", False)]


def test_a_bot_line_on_kick_uses_the_bot_sign_in(monkeypatch):
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details as sd

    used = []
    monkeypatch.setattr(sd, "allowed", lambda service, scope: used.append(("allowed", service)) or True)
    monkeypatch.setattr(sd, "_with_token", lambda service, call: used.append(("token", service)))
    moderation.say("kick", "me", "hello", as_bot=True)
    moderation.say("kick", "me", "hello")
    assert used == [("allowed", "kick-bot"), ("token", "kick-bot"), ("allowed", "kick"), ("token", "kick")]
