"""The chat bot (sprigcast/chat_bot.py): custom commands, moderators' !addcom, timed messages only while live,
the bot account's lines, and bringing timed messages in from StreamBridge."""

from __future__ import annotations

import json

import pytest

import sprigcast.chat_actions  # noqa: F401 - registers the real runners now, so a test's patched runner isn't overwritten when chat_bot imports it on first use
from sprigcast import chat_bot, community, plugin_hooks
from sprigcast.chat import ChatMessage


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="":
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
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": calls.append(as_bot))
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


def test_standings_give_the_month_board_and_what_each_viewer_can_spend():
    """For the Twitch extension: everyone ranked this month (as !top), each viewer's points to spend, the month."""
    import time

    chat_bot.add_points("twitch:1", 30, "Fern")
    chat_bot.add_points("kick:m", 50, "Moss")
    chat_bot.add_points("twitch:1", -10)
    ranked, balances, month = chat_bot.standings()
    assert [(r["key"], r["score"]) for r in ranked] == [("kick:m", 50), ("twitch:1", 30)]
    assert balances == {"twitch:1": 20, "kick:m": 50}
    assert month == community.month_of(time.time())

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
    assert sent[-2:] == [("Drink water", ("twitch",)), ("Drink water", ("kick",))]  # each place its own fill-ins and limit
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
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), what="": calls.append(("bot", (text, places))))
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


def test_a_refused_bot_line_goes_out_as_your_own_account(monkeypatch):
    """(user 2026-12-19 "so it never sends an error if a bot isnt signed in") the bot's send failing (an expired or
    refused bot sign-in) falls back to your account, with no refusal on the row."""
    from sprigcast.chat import moderation

    said, refused = [], []
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: f"{platform}-chan")
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "sprigbot")
    monkeypatch.setattr(chat_bot, "_refused", lambda what, platform, why: refused.append(why))

    kick_bot = moderation.ModerationError("Sign the Kick bot in again (Tools › Chat Bot).")

    def send(platform, channel, text, as_bot=False):
        if as_bot:
            raise kick_bot
        said.append(platform)

    def bot_send(channel, text):
        raise chat_bot.BotError("The bot's Twitch sign-in expired. Sign it in again (Tools › Chat Bot).")

    monkeypatch.setattr(moderation, "say", send)
    monkeypatch.setattr(chat_bot, "_bot_send", bot_send)
    chat_bot._send_now("hi", ("kick", "twitch"), what="command:x")
    assert said == ["kick", "twitch"] and refused == ["", ""]
    # (Fir) the place refusing the line itself stays a refusal: no second post as you, the amber note stays
    kick_bot = moderation.ModerationError("Kick doesn't allow links from this account.")
    said.clear(), refused.clear()
    chat_bot._send_now("hi", ("kick",), what="command:x")
    assert said == [] and refused == ["Kick doesn't allow links from this account."]


def test_a_bot_line_on_kick_uses_the_bot_sign_in(monkeypatch):
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details as sd

    used = []
    monkeypatch.setattr(sd, "allowed", lambda service, scope: used.append(("allowed", service)) or True)
    monkeypatch.setattr(sd, "_with_token", lambda service, call: used.append(("token", service)))
    moderation.say("kick", "me", "hello", as_bot=True)
    moderation.say("kick", "me", "hello")
    assert used == [("allowed", "kick-bot"), ("token", "kick-bot"), ("allowed", "kick"), ("token", "kick")]


def test_each_place_has_its_limit_and_a_long_line_goes_out_in_pieces(monkeypatch):
    """(user 2026-12-13) "each platform as a character limit ... if it passes the character limit it sends it in
    different messages": YouTube 200, Twitch and Kick 500, split between words, at most MOST_PARTS pieces."""
    from sprigcast.chat import moderation

    long = " ".join(f"word{n}" for n in range(70))  # 409 characters
    assert len(chat_bot.parts_for(long, "twitch")) == 1
    pieces = chat_bot.parts_for(long, "youtube")
    assert len(pieces) == 3 and all(len(p) <= 200 for p in pieces) and " ".join(pieces) == long
    assert len(chat_bot.split_message("x" * 5000, 200)) == chat_bot.MOST_PARTS  # never floods chat
    said, slept = [], []
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "mine")
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": None)
    monkeypatch.setattr(chat_bot.time, "sleep", slept.append)
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text, as_bot=False: said.append((platform, text)))
    chat_bot._send_now(long, ("youtube", "kick"))
    assert [p for p, _ in said] == ["youtube"] * 3 + ["kick"] and len(slept) == 2


def test_fill_ins_for_targets_commands_and_chance(sent, monkeypatch):
    """(user 2026-12-13) "it can pull usernames like something like suraruisuh hugged <name>, along with a variable
    to show available commands"."""
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "suraruisuh")
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {"catch": "Critter Catch"})
    setup([{"name": "hug", "reply": "{channel} hugged {target}"},
           {"name": "help", "reply": "Try {commands} on {place}"},
           {"name": "roll", "reply": "{user} rolled {random:1-6}, {pick:heads|tails}: {args} / {2}"},
           {"name": "kickonly", "reply": "hi", "places": ["kick"]}])
    assert chat_bot.heard(msg("!hug @Moss"), now=100.0, taken={}) == "suraruisuh hugged Moss"
    assert chat_bot.heard(msg("!help"), now=200.0, taken={}) == "Try !catch, !help, !hug, !roll on Twitch"
    answer = chat_bot.heard(msg("!roll big dice"), now=300.0, taken={})
    rolled = answer.split("rolled ")[1].split(",")[0]
    assert answer.startswith("Fern rolled ") and rolled in "123456" and answer.endswith(": big dice / dice")
    assert ("heads" in answer) != ("tails" in answer)
    assert chat_bot.fill_words("{unknown} stays {user}", "twitch") == "{unknown} stays"  # timed: no one asked


def test_place_details_come_from_the_place_asked_on(sent, monkeypatch):
    """(user 2026-12-13) "stuff like uptime and other suggestions from the command list that might need variables
    to pull the data ... from twitch kick, and youtube": {game}, {title}, {viewers} per place, never waiting."""
    from sprigcast import channel_info
    from sprigcast.output import viewer_counts

    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "chan")
    monkeypatch.setattr(channel_info, "category", lambda where: channel_info.Category(
        f"{where}-1", "Minecraft" if where == "twitch" else "Just Chatting", "", f"{where} title"))
    monkeypatch.setattr(viewer_counts, "_twitch", lambda: 1234)
    monkeypatch.setattr(viewer_counts, "_kick", lambda: None)  # Kick doesn't see it live yet
    monkeypatch.setattr(chat_bot, "_youtube_now", lambda video: {"title": "YT title", "viewers": "56"})
    chat_bot._info_lookup(("twitch", "kick", "youtube"), "vid")
    setup([{"name": "info", "reply": "{title} | {game} | {viewers}", "places": ["twitch", "youtube", "kick"]}])
    assert chat_bot.heard(msg("!info"), now=100.0, taken={}) == "twitch title | Minecraft | 1,234"
    assert chat_bot.heard(msg("!info", platform="kick"), now=200.0, taken={}) == "kick title | Just Chatting |"
    # YouTube has no game of its own: Twitch's
    assert chat_bot.heard(msg("!info", platform="youtube"), now=300.0, taken={}) == "YT title | Minecraft | 56"


def test_place_details_are_read_only_while_live_and_in_use(monkeypatch):
    from sprigcast.core import workers

    ran = []
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": ran.append(a))
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "chan" if platform != "kick" else "")
    live = [None]
    monkeypatch.setattr(chat_bot, "_live_since", lambda: live[0])
    setup([{"name": "hi", "reply": "hello {user}"}])
    chat_bot._wants_info(100.0)
    live[0] = 1.0
    chat_bot._wants_info(200.0)
    assert ran == []  # nothing uses them
    setup([{"name": "so", "reply": "Playing {GAME}"}])
    chat_bot.RUN.info_at = -1e9
    chat_bot._wants_info(300.0)
    chat_bot._wants_info(310.0)  # read at most once a minute
    assert ran == [(("twitch", "youtube"), "chan")]


def test_shout_out_and_follow_age_are_asked_off_the_window_thread(monkeypatch):
    from sprigcast.core import workers

    later, out = [], []
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": later.append((fn, a)))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="": out.append((text, places)))
    monkeypatch.setattr(chat_bot, "_target_game", lambda platform, name: "Celeste" if name == "@Moss" else "")
    monkeypatch.setattr(chat_bot, "_follow_age", lambda platform, message: "2 years, 3 months")
    setup([{"name": "so", "reply": "Go see {target}, last seen playing {targetgame}!"},
           {"name": "followage", "reply": "{user} has followed for {followage}"}])
    assert chat_bot.heard(msg("!so @Moss"), now=100.0, taken={}) == "Go see Moss, last seen playing !"
    assert out == []  # nothing waited on the web here
    for fn, args in later:
        fn(*args)
    assert out == [("Go see Moss, last seen playing Celeste!", ("twitch",))]
    chat_bot.heard(msg("!followage"), now=200.0, taken={})
    later[-1][0]()
    assert out[-1] == ("Fern has followed for 2 years, 3 months", ("twitch",))
    assert chat_bot._since("2020-01-01T00:00:00Z").endswith(("year", "years", "month", "months"))


def test_a_command_action_runs_after_its_reply(sent, monkeypatch):
    """(user 2026-12-13) !so with the platform's shoutout, !clip, !marker, one shared !timeout / !ban: the backend's
    runner does it on a helper thread; a worded failure is said in chat."""
    from sprigcast.core import workers

    later, out, ran = [], [], []
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": later.append((fn, a)))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="": out.append((text, places)))

    class ActionError(Exception):
        pass

    def shout(message, args):
        ran.append((message.user, args))
        raise ActionError("Twitch allows one shout-out every 2 minutes.")

    monkeypatch.setitem(chat_bot.ACTION_RUNNERS, "shoutout", shout)
    data, _ = chat_bot.add_presets(chat_bot.defaults(), ["so"])
    chat_bot.save(data, taken={})
    chat_bot.heard(msg("!so @Moss", badges=("moderator",)), now=100.0, taken={})
    for fn, args in later:
        fn(*args)
    assert ran == [("Fern", ["@Moss"])]
    assert out == [("Twitch allows one shout-out every 2 minutes.", ("twitch",))]  # and not the "Go check out" reply


def test_a_commands_reply_waits_for_its_action_to_work(sent, monkeypatch):
    """"!ban x" said "x is banned everywhere" before the ban ran, also when it was then refused."""
    from sprigcast.core import workers

    later, out = [], []
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": later.append((fn, a)))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="": out.append(text))
    monkeypatch.setitem(chat_bot.ACTION_RUNNERS, "ban", lambda message, args: "Done on Twitch; Kick: Sign in again.")
    data, _ = chat_bot.add_presets(chat_bot.defaults(), ["ban"])
    chat_bot.save(data, taken={})
    chat_bot.heard(msg("!ban @Spam", badges=("moderator",)), now=100.0, taken={})
    assert out == []  # nothing said before the ban runs
    for fn, args in later:
        fn(*args)
    assert out == ["Spam is banned everywhere.", "Done on Twitch; Kick: Sign in again."]


def test_groups_list_yours_first_then_a_to_z():
    entries = [{"name": "zed", "group": "Fun"}, {"name": "b"}, {"name": "a", "group": ""},
               {"name": "mod", "group": "Mod Tools"}, {"name": "ace", "group": "Fun"}]
    assert [(g, [e["name"] for e in es]) for g, es in chat_bot.grouped(entries)] \
        == [("", ["a", "b"]), ("Fun", ["ace", "zed"]), ("Mod Tools", ["mod"])]
    assert all(len(chat_bot.preset(p[0])["reply"]) <= 200 for p in chat_bot.PRESETS)  # YouTube's limit


def test_points_games_answer_in_chat_and_a_plugin_duel_wins(sent, monkeypatch):
    """(user 2026-12-17) the points games built into the Chat Bot: they bet the viewer's points, Test Chat only
    describes them, and Chat Walkers' own !duel answers when its duels are on."""
    from sprigcast import chat_games

    chat_games.TABLE.reset()
    monkeypatch.setattr(chat_bot, "_live_since", lambda: 0.0)
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(chat_games.random, "random", lambda: 0.0)  # roulette wins
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    data["games"] = {"enabled": True, "min_bet": 10}
    chat_bot.save(data, taken={})
    chat_bot.add_points("twitch:f", 100, "Fern")
    assert "won 50 Leaves at roulette" in chat_bot.heard(msg("!roulette 50", user_id="f"), now=10.0, taken={})
    assert [text for text, _ in sent] == ["🎯 Fern won 50 Leaves at roulette and now has 150!"]  # said once
    assert chat_bot.points_of("twitch:f") == 150
    assert "roulette" in chat_bot.commands_for("twitch")
    tried = chat_bot.try_line("!slots 20")
    assert "Test Chat bets no Leaves" in tried["reply"] and chat_bot.points_of("twitch:f") == 150
    assert chat_bot.heard(msg("!duel @moss 10", user_id="f"), now=100.0, taken={"duel": "Chat Walkers"}) == ""
    data["commands"] = [{"name": "slots", "reply": "x"}]
    with pytest.raises(ValueError, match="points game"):
        chat_bot.save(data, taken={})
    chat_games.TABLE.reset()


def test_every_bot_reply_is_said_once(sent, monkeypatch):
    """(user 2026-12-19) the bot posted each !roulette and !slots result twice: a game said its answer and heard()
    said it again. Each kind of reply goes out once."""
    from sprigcast import chat_games

    chat_games.TABLE.reset()
    monkeypatch.setattr(chat_bot, "_live_since", lambda: 0.0)
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(chat_games.random, "random", lambda: 0.0)
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    data["games"] = {"enabled": True, "min_bet": 10, "cooldown_s": 0}
    data["commands"] = [{"name": "hi", "reply": "Hello {user}"}]
    chat_bot.save(data, taken={})
    chat_bot.add_points("twitch:f", 500, "Fern")
    chat_bot.add_points("twitch:m", 500, "Moss")
    lines = [("!hi", "f", 1.0), ("!slots 20", "f", 2.0), ("!roulette 20", "f", 3.0), ("!roulette", "f", 4.0),
             ("!coinflip heads 20", "f", 5.0), ("!duel @Moss 20", "f", 6.0), ("!accept", "m", 7.0),
             ("!pot 20", "f", 8.0), ("!hii", "f", 9.0)]
    for text, uid, at in lines:
        user = "Moss" if uid == "m" else "Fern"
        before = len(sent)
        answer = chat_bot.heard(msg(text, user=user, user_id=uid), now=at, taken={})
        assert len(sent) - before == (1 if answer else 0), text
    chat_games.TABLE.reset()


def test_game_wins_never_climb_the_boards_and_help_lines_give_no_xp(sent, monkeypatch):
    """A win at the points games is points moved, not earned: betting often can't climb this month's board. And
    XP per game comes only from a game really played, not from "Use !slots <bet>"."""
    from sprigcast import chat_games

    chat_games.TABLE.reset()
    monkeypatch.setattr(chat_bot, "_live_since", lambda: 0.0)
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(chat_games.random, "random", lambda: 0.0)  # roulette wins
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    data["levels"]["enabled"] = True
    data["games"] = {"enabled": True, "min_bet": 10, "cooldown_s": 0}
    chat_bot.save(data, taken={})
    chat_bot.add_points("twitch:f", 100, "Fern")
    month = chat_bot._ledger()["viewers"]["twitch:f"]["month"]
    for at in (1.0, 2.0, 3.0):
        chat_bot.heard(msg("!roulette 50", user_id="f"), now=at, taken={})
    row = chat_bot._ledger()["viewers"]["twitch:f"]
    assert row["points"] > 100 and row["month"] == month and row["earned"] == month
    if "twitch" in chat_bot.load()["levels"]["places"]:
        xp = chat_bot.xp_of("twitch:f")
        assert xp > 0  # games really played give XP
        chat_bot.heard(msg("!slots", user_id="f"), now=20.0, taken={})  # a help line
        assert chat_bot.xp_of("twitch:f") == xp
    chat_games.TABLE.reset()


def test_the_games_board_keeps_biggest_wins_and_streaks_and_starts_each_month(sent, monkeypatch, tmp_path):
    """(user 2026-12-23 "implement all") !wins: biggest single win this month, streaks, and the asker's own."""
    from sprigcast import chat_games

    chat_games.TABLE.reset()
    monkeypatch.setattr(chat_bot, "_live_since", lambda: 0.0)
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(chat_bot, "_ledger_path", lambda: tmp_path / "chat-bot-points.json")
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    data["games"] = {"enabled": True, "min_bet": 10, "cooldown_s": 0}
    chat_bot.save(data, taken={})
    chat_bot.add_points("twitch:f", 1000, "Fern")
    chat_bot.add_points("twitch:m", 1000, "Moss")
    for net in (200, 50, 80):
        chat_bot.games_record("twitch:f", net, "Fern")
    chat_bot.games_record("twitch:m", 500, "Moss")
    chat_bot.games_record("twitch:m", -100, "Moss")
    board = chat_bot.games_board("twitch:m")
    assert [(r["name"], r["best"]) for r in board["wins"]] == [("Moss", 500), ("Fern", 200)]
    assert board["streak"] == {"name": "Fern", "best": 3} and board["mine"] == {"best": 500, "streak": 0}
    answer = chat_bot.heard(msg("!bigwins", user="Moss", user_id="m"), now=5.0, taken={})
    assert answer.startswith("🏆 Biggest wins this month: 1. Moss 500")
    chat_bot.save_points()
    chat_bot._LEDGER.clear()  # read back from the file: the board's fields are kept
    chat_bot._STORE.clear()
    assert chat_bot.games_board()["wins"][0]["best"] == 500
    chat_bot.reset_points("month")
    row = chat_bot._ledger()["viewers"]["twitch:m"]
    assert chat_bot.games_board()["wins"] == [] and row["win_ever"] == 500  # all-time best stays
    chat_games.TABLE.reset()


def test_your_own_wins_command_keeps_its_word_and_apps_turn_the_games_on_and_off():
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    data["games"] = {"enabled": True}
    data["commands"] = [{"name": "bigwins", "reply": "We won 3 matches today!"}]
    out = chat_bot.save(data, taken={})
    games = chat_bot.load()["games"]
    assert games["on"]["wins"] is False and games["on"]["slots"] is True  # no error, the board steps aside
    assert chat_bot.set_games_on(False) == {"on": False, "pointsOn": True}
    assert chat_bot.load()["games"]["enabled"] is False
    assert chat_bot.set_games_on(None)["on"] is False and chat_bot.set_games_on(True)["on"] is True
    assert chat_bot.phone_list()["games"] == {"on": True}
    assert out is None or isinstance(out, dict)


def test_plugins_reward_chat_bot_points_only_while_points_are_on():
    data = chat_bot.defaults()
    chat_bot.save(data, taken={})
    assert chat_bot.reward("twitch:r", 25, "Rue") == 0
    data["points"]["enabled"] = True
    chat_bot.save(data, taken={})
    before = chat_bot.points_of("twitch:r")
    assert chat_bot.reward("twitch:r", 25, "Rue") == 25 and chat_bot.points_of("twitch:r") == before + 25


def test_plugin_words_cover_every_plugin_command(sent):
    """!wave is Chat Walkers': typo help never asks "Did you mean !wake?" (user 2026-12-20, 24/7 stream)."""
    from types import SimpleNamespace

    sources = [SimpleNamespace(kind="chat_walkers", settings={"royale": True}),
               SimpleNamespace(kind="video_requests", settings={"chat_command": "!SR"}),
               SimpleNamespace(kind="instant_replay", settings={"chat_on": False})]
    words = chat_bot.plugin_words(SimpleNamespace(col=SimpleNamespace(sources=sources)))
    for word in ("walker", "jump", "wave", "dance", "sleep", "royale", "sr", "skip"):
        assert words[word] in ("Chat Walkers", "Video Requests"), word
    assert "join" not in words  # the ready-made !join raffle keeps its word
    assert "replay" not in words and "duel" not in words  # off: chat can't use them
    setup([{"name": "wake", "reply": "Good morning!"}])
    assert chat_bot.heard(msg("!wave"), now=10.0, taken=words) == ""
    assert chat_bot.heard(msg("!wkae"), now=10.0, taken=words) == "Did you mean !wake?"


def test_the_raffle_only_while_open_and_situational_commands_arent_listed(sent):
    """(Maple, 24/7 stream 2026-12-20) !join says nothing until a moderator opens a raffle, and !commands leaves out
    commands that only work while something runs."""
    from sprigcast import chat_extras

    chat_extras.STREAM.__init__()
    data = chat_bot.defaults()
    data["commands"] = [chat_bot.preset("join"), chat_bot.preset("raffle"),
                        {"name": "hi", "reply": "Hi {user}"}]
    for c in data["commands"]:
        c.update(cooldown_s=0, viewer_cooldown_s=0)
    chat_bot.save(data, taken={})
    assert chat_bot.heard(msg("!join"), taken={}) == ""
    assert "Start one with !raffle open" in chat_bot.heard(msg("!raffle", badges=("moderator",)), taken={})
    assert chat_bot.heard(msg("!raffle open"), taken={}) != "🎟️ A raffle is open! Type !join to enter."  # viewers can't
    assert chat_bot.heard(msg("!raffle open", badges=("moderator",)), taken={}) \
        == "🎟️ A raffle is open! Type !join to enter."
    assert "in the raffle! (1 in so far)" in chat_bot.heard(msg("!join"), taken={})
    assert "Fern on Twitch" in chat_bot.heard(msg("!raffle", badges=("moderator",)), taken={})
    assert chat_bot.heard(msg("!join", user="Moss", user_id="m"), taken={}) == ""  # drawn: closed again
    words = chat_bot.commands_for("twitch")
    assert "join" not in words and "hi" in words and "raffle" in words
    from sprigcast import extension_link

    assert "join" not in [row[0] for row in extension_link.bot_commands(chat_bot.load())]


def test_a_refused_action_gives_the_points_back(sent, monkeypatch):
    """A command that costs points took them before its Also Does ran, and kept them when the action was refused
    (a busy voice, a clip that can't be made). Nothing happened for the viewer, so they get them back; once the first
    action worked the points stay spent."""
    from sprigcast.core import workers

    later, out, works = [], [], {"sound": False}
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": later.append((fn, a)))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="": out.append(text))
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})

    def clip(message, args):
        raise ValueError("A clip can't be made right now.")

    def sound(message, args, target=""):
        if not works["sound"]:
            raise ValueError("That sound is missing.")

    monkeypatch.setitem(chat_bot.ACTION_RUNNERS, "clip", clip)
    monkeypatch.setitem(chat_bot.ACTION_RUNNERS, "sound", sound)
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    data["commands"] = [{"name": "boom", "reply": "Boom!", "cost": 25, "cooldown_s": 0, "viewer_cooldown_s": 0,
                         "also": [{"kind": "sound", "target": "boom.wav"}, {"kind": "clip"}]}]
    chat_bot.save(data, taken={})
    chat_bot._chatted(msg("hi", user="Fern", user_id="f"), 0.0)
    chat_bot.add_points("twitch:f", 60)

    def use():
        later.clear(), out.clear()
        chat_bot.heard(msg("!boom", user="Fern", user_id="f"), taken={})
        for fn, args in later:
            fn(*args)

    use()
    assert out == ["That sound is missing."] and chat_bot.points_of("twitch:f") == 60  # given back
    works["sound"] = True
    use()
    assert out == ["A clip can't be made right now."] and chat_bot.points_of("twitch:f") == 35  # the sound played


def test_two_youtube_streams_sharing_a_chat_get_a_line_once(monkeypatch):
    """(Maple 2026-12-26, the 24/7 show) A plugin's line went out twice on YouTube, once per broadcast. Streams with a
    chat each still get it once each; streams that share one chat get it once; a chat that can't be looked up stays."""
    from sprigcast.chat import moderation

    monkeypatch.setattr(chat_bot, "youtube_rooms", lambda: ["wide", "tall", "third"])
    asked = []
    monkeypatch.setattr(moderation, "_youtube", lambda call, account="youtube": (asked.append(1), call("token")))
    chats = {"wide": "chat-1", "tall": "chat-1"}

    def look(method, token_method, path, *rest):
        video = path.rpartition("id=")[2]
        return {"items": [{"liveStreamingDetails": {"activeLiveChatId": chats.get(video, "")}}]}

    from sprigcast.output import stream_details

    monkeypatch.setattr(stream_details, "_yt", lambda token, method, path, *rest: look(method, token, path))
    monkeypatch.setattr(moderation, "_yt_chats", {})
    assert chat_bot._targets("youtube") == [("youtube", "wide"), ("youtube", "third")]
    assert chat_bot._targets("youtube@tall") == [("youtube", "tall")]  # a reply still goes where it was asked
    chats["tall"] = "chat-2"
    monkeypatch.setattr(moderation, "_yt_chats", {})
    assert chat_bot._targets("youtube") == [("youtube", "wide"), ("youtube", "tall"), ("youtube", "third")]
    monkeypatch.setattr(moderation, "_youtube", lambda call, account="youtube": 1 / 0)  # signed out: nothing is lost
    monkeypatch.setattr(moderation, "_yt_chats", {})
    assert chat_bot._targets("youtube") == [("youtube", "wide"), ("youtube", "tall"), ("youtube", "third")]


def test_where_the_points_went_is_kept_and_logged_without_who(sent, monkeypatch, caplog, tmp_path):
    """(Maple 2026-12-26) A viewer's Leaves dropped 100 and only 50 could be traced: the file held totals only and the
    log no spends. Each spend is now a log line (amount, what for, place, never who) and one of the viewer's last 10."""
    import logging

    monkeypatch.setattr(chat_bot, "_ledger_path", lambda: tmp_path / "chat-bot-points.json")
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    data["commands"] = [{"name": "hydrate", "reply": "Drink!", "cost": 25, "cooldown_s": 0, "viewer_cooldown_s": 0}]
    chat_bot.save(data, taken={})
    chat_bot.add_points("twitch:f", 200, "Fernando")
    assert chat_bot.spends("twitch:f") == []  # earning isn't spending
    with caplog.at_level(logging.INFO, logger=chat_bot.log.name):
        chat_bot.heard(msg("!hydrate", user="Fernando", user_id="f"), taken={})
        assert chat_bot.spend("twitch:f", 50, why="Acorn Toss")
        assert not chat_bot.spend("twitch:f", 5000, why="too much")  # refused: nothing taken, nothing noted
        chat_bot.add_points("twitch:f", -30, earned=False)  # a lost bet
        chat_bot.refund("twitch:f", 50)
    rows = chat_bot.spends("twitch:f")
    assert [(r["amount"], r["why"]) for r in rows][2:] == [(50, "Acorn Toss"), (25, "!hydrate")]
    assert [r["amount"] for r in rows[:2]] == [-50, 30] and all(r["at"] > 0 for r in rows)
    assert chat_bot.points_of("twitch:f") == 200 - 25 - 50 - 30 + 50
    said = [r.getMessage() for r in caplog.records if "points spent" in r.getMessage() or "given back" in r.getMessage()]
    assert "chat bot: 50 points spent (Acorn Toss, twitch)" in said and "chat bot: 25 points spent (!hydrate, twitch)" in said
    assert len(said) == 4 and not any("fernando" in line.lower() or ":f" in line for line in said)
    for _ in range(30):
        chat_bot.spend("twitch:f", 1, why="many")
    assert len(chat_bot.spends("twitch:f")) == chat_bot.SPENT_KEPT
    chat_bot.save_points()  # and they come back from the file
    chat_bot._LEDGER.clear()
    chat_bot._STORE.clear()
    assert len(chat_bot.spends("twitch:f")) == chat_bot.SPENT_KEPT and chat_bot.spends("twitch:f")[0]["why"] == "many"


def test_points_count_on_tiktok_while_tikfinity_is_on(sent, monkeypatch, tmp_path):
    """(user 2026-12-26 "points for tiktok") TikTok has no sign-in, so its points are kept for the TikTok that
    TikFinity reads: earned and spent while Tools → TikFinity is on and TikTok is picked, waiting while it's off."""
    import json

    path = tmp_path / "chat-bot-points.json"
    monkeypatch.setattr(chat_bot, "_ledger_path", lambda: path)
    monkeypatch.setattr(chat_bot, "_live_since", lambda: 0.0)
    on = {"tikfinity": False}
    monkeypatch.setattr(chat_bot, "_tikfinity_on", lambda: on["tikfinity"])

    def again():  # who's signed in is read again
        chat_bot._OWNERS.update(at=-1e9, now=None)

    data = chat_bot.defaults()
    assert "tiktok" not in data["points"]["places"]  # a pick, off until turned on
    data["points"].update(enabled=True, per_message=5, places=["twitch", "tiktok", "nowhere"])
    assert chat_bot.save(data, taken={})["points"]["places"] == ["twitch", "tiktok"]
    fan = msg("hi", user="Juniper", user_id="7001", platform="tiktok")
    again()
    chat_bot._chatted(fan, 0.0)
    assert chat_bot.points_of("tiktok:7001") == 0  # TikFinity is off: nothing to count them under
    on["tikfinity"] = True
    again()
    chat_bot._chatted(fan, 1.0)
    chat_bot._chatted(fan, 2.0)
    assert chat_bot.points_of("tiktok:7001") == 10 and chat_bot.owners()["tiktok"] == chat_bot.TIKTOK_OWNER
    assert chat_bot.spend("tiktok:7001", 4, why="2 Honey Basket") and chat_bot.points_of("tiktok:7001") == 6
    chat_bot.save_points()
    assert json.loads(path.read_text())["accounts"]["tiktok:tikfinity"]["tiktok:7001"]["points"] == 6
    on["tikfinity"] = False  # turned off: they wait, never deleted
    again()
    assert chat_bot.points_of("tiktok:7001") == 0 and not chat_bot.spend("tiktok:7001", 1)
    chat_bot.save_points()
    assert json.loads(path.read_text())["accounts"]["tiktok:tikfinity"]["tiktok:7001"]["points"] == 6
    on["tikfinity"] = True
    again()
    assert chat_bot.points_of("tiktok:7001") == 6


def test_a_send_is_one_log_line_naming_its_places(monkeypatch, caplog):
    """(Maple 2026-12-26) With two YouTube broadcasts every send was logged twice, 183 lines in one review."""
    import logging

    from sprigcast.chat import moderation

    monkeypatch.setattr(chat_bot, "_targets", lambda place: {"twitch": [("twitch", "me")], "kick": [("kick", "me")],
                                                             "youtube": [("youtube", "wide"), ("youtube", "tall")]}[place])
    monkeypatch.setattr(chat_bot, "_bot_say", lambda platform, channel, part, as_bot: True)
    monkeypatch.setattr(chat_bot, "_youtube_may_send", lambda what, parts: "")

    def kick_says_no(platform, channel, part, as_bot):
        if platform == "kick":
            raise moderation.ModerationError("Kick said no.")
        return True

    with caplog.at_level(logging.INFO, logger=chat_bot.log.name):
        chat_bot._send_now("A wild one wandered in!", ("twitch", "youtube"), True, "", "critter_catch")
        monkeypatch.setattr(chat_bot, "_bot_say", kick_says_no)
        chat_bot._send_now("Hello", ("kick", "twitch"), True, "timer:t1")
    lines = [r.getMessage() for r in caplog.records if "line sent" in r.getMessage()]
    assert lines == ["chat bot: line sent on twitch, youtube x2 (critter_catch)", "chat bot: line sent on twitch (timer:t1)"]
    assert "wandered" not in caplog.text and "Hello" not in caplog.text  # never the words


@pytest.fixture
def mods(monkeypatch):
    """Auto Mod and the moderation log in memory, and helper-thread jobs run at once."""
    from sprigcast.chat import automod, mod_log, moderation
    from sprigcast.core import workers

    mod = automod.AutoMod(path=None)
    mod.apply({"on": True, "act": True, "rules": {"links": True}, "max_links": 0}, save=False)
    mod.channel = lambda platform: "mychannel"
    book = mod_log.ModLog(path=None)
    mod.logged = book.note
    monkeypatch.setitem(automod._ONE, "it", mod)
    monkeypatch.setitem(mod_log._ONE, "it", book)
    monkeypatch.setattr(workers, "run", lambda job, *args, name="": job(*args))
    calls = []
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, *a: calls.append(("said", text)))
    monkeypatch.setattr(moderation, "act", lambda platform, channel, action, **k: calls.append(
        (action, platform, k.get("user_id"))))
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text, **k: calls.append(("said", text)))
    chat_bot.RUN.reset()
    return mod, book, calls


def test_a_moderators_permit_really_lets_the_link_through(sent, mods):
    mod, book, _ = mods
    setup()
    assert chat_bot.heard(msg("!permit @Moss", user="Fern")) == ""  # a viewer can't
    assert not mod.permitted("moss")
    answer = chat_bot.heard(msg("!permit @Moss", user="Mod", badges=("moderator",)))
    assert "Moss" in answer and "60 seconds" in answer and sent[-1][0] == answer
    assert mod.check(ChatMessage(platform="twitch", user="Moss", text="https://clips.example/1", user_id="u9", id="m1")) == ""
    assert [(r["action"], r["by"], r["mod"], r["user"]) for r in book.rows()] == [("permit", "mod", "Mod", "Moss")]


def test_the_ready_made_permit_keeps_its_own_words_and_gives_the_pass(sent, mods):
    mod, _, _ = mods
    setup([{"name": "permit", "reply": "{target}, go ahead 🔗", "who": "moderators"}])
    assert chat_bot.heard(msg("!permit Moss", user="Mod", badges=("moderator",))) == "Moss, go ahead 🔗"
    assert mod.permitted("moss")
    mod.apply({"mod_commands": False}, save=False)
    chat_bot.heard(msg("!permit Reed", user="Mod", badges=("moderator",)))
    assert not mod.permitted("reed")  # turned off: only your own command's words


def test_a_nuke_asks_once_then_times_out_who_typed_the_word(sent, mods):
    mod, book, calls = mods
    setup()
    for n, (user, text) in enumerate((("Ann", "free raffle"), ("Cat", "raffle now"), ("Ben", "hello"))):
        mod.check(ChatMessage(platform="twitch", user=user, text=text, user_id=f"u{n}", id=f"m{n}"))
    boss = {"user": "Mod", "badges": ("moderator",), "user_id": "mod1"}
    assert chat_bot.heard(msg("!nuke raffle", user="Ann", user_id="u0")) == "" and calls == []  # a viewer can't
    asked = chat_bot.heard(msg("!nuke raffle", **boss), now=100.0)
    assert asked.startswith("2 lines from 2 chatters") and "raffle" not in asked and calls == []
    assert chat_bot.heard(msg("!nuke raffle", user="Other", badges=("moderator",), user_id="mod2"), now=101.0) == asked
    assert chat_bot.heard(msg("!nuke raffle", **boss), now=200.0) == asked and calls == []  # too late: asked again
    assert chat_bot.heard(msg("!nuke raffle", **boss), now=210.0) == ""
    assert calls == [("timeout", "twitch", "u0"), ("timeout", "twitch", "u1"),
                     ("said", "2 chatters timed out for 1 minute.")]
    assert [r["user"] for r in book.rows(action="timeout")] == ["Cat", "Ann"]
    assert chat_bot.heard(msg("!nuke nothinghere", **boss)) == "No line in the last few minutes has that."


def test_a_moderators_warn_reaches_the_chatter_and_never_another_moderator(sent, mods, monkeypatch):
    from sprigcast.chat import to_apps

    mod, book, calls = mods
    setup()
    monkeypatch.setattr(to_apps, "seen", lambda name: {
        "moss": {"twitch": ("u9", ())}, "helper": {"twitch": ("u8", ("moderator",))}}.get(name.lower(), {}))
    boss = {"user": "Mod", "badges": ("moderator",)}
    assert chat_bot.heard(msg("!warn @Moss no spoilers please", **boss)) == ""
    assert calls == [("said", "@Moss no spoilers please")]
    assert [(r["action"], r["mod"], r["user"], r["why"]) for r in book.rows()] == [
        ("warn", "Mod", "Moss", "no spoilers please")]
    assert chat_bot.heard(msg("!warn Helper stop", **boss)) == "" and len(calls) == 1
    assert chat_bot.heard(msg("!warn Nobody stop", **boss)) == "SprigCast hasn't seen Nobody in this chat."
    chat_bot.heard(msg("!warn Moss", **boss))
    assert calls[-1] == ("said", "@Moss " + mod.settings["warning"])


def test_lock_makes_twitch_chat_followers_only_for_ten_minutes(sent, mods, monkeypatch):
    from sprigcast import chat_actions, chat_modes

    _, book, calls = mods
    setup()
    state, later = {"followersOnly": -1}, []
    monkeypatch.setattr(chat_modes, "get", lambda: {"places": {"twitch": dict(state)}})
    monkeypatch.setattr(chat_modes, "set_modes", lambda changes, place="": state.update(changes))
    monkeypatch.setattr(chat_actions, "_later", lambda seconds, job, what: later.append((seconds, job)))
    boss = {"user": "Mod", "badges": ("moderator",)}
    assert chat_bot.heard(msg("!lock", user="Viewer")) == "" and state["followersOnly"] == -1
    chat_bot.heard(msg("!lock", **boss))
    assert state["followersOnly"] == 0 and calls == [("said", "Chat is followers-only for 10 minutes.")]
    chat_bot.heard(msg("!lock", **boss))  # already on: nothing more
    assert len(calls) == 1 and len(later) == 1 and later[0][0] == 600
    later[0][1]()  # ten minutes on
    assert state["followersOnly"] == -1 and calls[-1] == ("said", "Chat is open to everyone again.")
    assert [r["action"] for r in book.rows()] == ["unlock", "lock"]
    state["followersOnly"] = 30  # your own followers-only: a lock leaves it, and unlock doesn't end it
    chat_bot.heard(msg("!lock", **boss))
    chat_bot.heard(msg("!unlock", **boss))
    assert state["followersOnly"] == 30 and len(calls) == 2


def test_a_timed_message_on_a_schedule_is_said_at_its_clock_time_and_leaves_the_rotation(sent, monkeypatch):
    clock = ["17:59"]
    monkeypatch.setattr(chat_bot, "_live_since", lambda: 0.0)
    monkeypatch.setattr(chat_bot.time, "strftime", lambda fmt, *a: clock[0] if fmt == "%H:%M" else "x")
    setup(every_min=10, min_lines=0, shuffle=False,
          items=[{"text": "Raffle at six!", "at": ["18:00", "9:05", "25:00", "nope", "18:00"]}, {"text": "Follow!"}])
    assert chat_bot.load()["timed"]["items"][0]["at"] == ["09:05", "18:00"]
    assert chat_bot.timed(0.0) == "" and chat_bot.timed(1.0) == ""
    clock[0] = "18:00"
    assert chat_bot.timed(30.0) == "Raffle at six!"
    assert chat_bot.timed(31.0) == "" and chat_bot.timed(59.0) == ""  # once for that minute
    assert chat_bot.timed(601.0) == "Follow!" and chat_bot.timed(1202.0) == "Follow!"  # the rotation is the rest
    clock[0] = "18:01"
    assert chat_bot.timed(1203.0) == ""


def test_math_fill_in_works_out_small_sums_and_nothing_else(sent):
    assert chat_bot.math_words("2+3*4") == "14" and chat_bot.math_words("(1,000 + 500) / 4") == "375"
    assert chat_bot.math_words("10 / 4") == "2.5" and chat_bot.math_words("2^10") == "1,024"
    assert chat_bot.math_words("7 x 6") == "42" and chat_bot.math_words("-3 + 1") == "-2"
    for bad in ("1/0", "__import__('os')", "9**9**9", "2**999", "abc", "", "1+", "9" * 90):
        assert chat_bot.math_words(bad) == ""
    setup([{"name": "double", "reply": "{1} doubled is {math:{1}*2} and {math:oops} is nothing"}])
    assert chat_bot.heard(msg("!double 21"), taken={}) == "21 doubled is 42 and is nothing"
    chat_bot.RUN.reset()
    assert chat_bot.heard(msg("!double __class__"), taken={}) == "__class__ doubled is and is nothing"
