"""The AI beside the Chat Bot (user 2026-12-22): hellos, thank-yous, level-ups and shoutouts in its own words, and
answers that know a viewer's level, title, points and streak."""

from __future__ import annotations

import time

import pytest

from sprigcast import chat_ai, chat_bot, chat_extras, chat_levels
from sprigcast.chat import ChatMessage
from sprigcast.core import workers
from sprigcast.events import StreamEvent


@pytest.fixture
def stage(monkeypatch):
    """Live on Twitch with the Chat Bot's hellos, levels, points and thank-yous on, and a model that says `answers`."""
    sent, asked, answers = [], [], []
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="", who="": sent.append(text))
    monkeypatch.setattr(workers, "run", lambda fn, *a, name="", **k: fn(*a, **k))
    monkeypatch.setattr(chat_bot, "bot_names", lambda: {"sproutbot"})
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "sproutbot")
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "moplet")
    monkeypatch.setattr(chat_bot, "_owned", lambda key: True)
    monkeypatch.setattr(chat_bot, "plugin_words", lambda api=None: {})
    monkeypatch.setattr(chat_bot, "_live_since", lambda: time.monotonic() - 3960)
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch"})

    def ask(setting, system, line, most=400, kind="reply", load_s=0, turns=()):
        asked.append((system, line, turns))
        found = answers.pop(0) if answers else ""
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(chat_ai, "ask", ask)
    data = chat_bot.defaults()
    for key in ("levels", "points", "first", "thanks"):
        data[key]["enabled"] = True
    data["commands"] = [{"name": "so", "reply": "Go see {target}!", "who": "moderators"},
                        {"name": "discord", "reply": "Join us!"}]
    chat_bot.save(data, {})
    turn_on("openai")
    chat_ai.GATE.busy, chat_ai.GATE.last = False, -1e9
    chat_ai.GATE.viewer.clear()
    return sent, asked, answers


def turn_on(provider: str, **more) -> None:
    chat_ai.save({"enabled": True, "provider": provider, "voice": {"enabled": True}, **more})


def line(text, user="Fern", uid="7", badges=()):
    return ChatMessage(platform="twitch", user=user, text=text, user_id=uid, badges=badges)


def level_twelve() -> None:
    setting = chat_bot.load()["levels"]
    chat_bot._ledger()["viewers"]["twitch:7"] = {"name": "Fern", "points": 340, "earned": 340, "month": 0,
                                                 "xp": chat_levels.total(12, setting), "vip": False}


def test_off_until_turned_on_and_then_only_what_you_pick():
    assert not chat_ai.load()["voice"]["enabled"] and chat_ai.load()["knows"]
    assert not chat_ai.voice_wants("first", "twitch")
    turn_on("openai", voice={"enabled": True, "raid": False})
    assert chat_ai.voice_wants("first", "twitch") and chat_ai.voice_wants("follow", "twitch")
    assert not chat_ai.voice_wants("raid", "twitch")
    assert not chat_ai.voice_wants("first", "tiktok")  # AI Replies isn't on there


def test_a_rewrite_keeps_names_titles_and_numbers():
    words, keep = "Thanks for 14 months, Sprout Fern!", ("Sprout Fern",)
    assert chat_ai.voiced_right("Sprout Fern, 14 months already?!", words, keep)
    assert not chat_ai.voiced_right("Fern, 14 months already?!", words, keep)
    assert not chat_ai.voiced_right("Sprout Fern, so many months!", words, keep)
    assert not chat_ai.voiced_right("Sprout Fern, 14 months and 3 days!", words, keep)
    assert not chat_ai.voiced_right("Sprout Fern has 14 months, she's great!", words, keep)
    assert not chat_ai.voiced_right("Mossy is here!", "Thanks for the follow, Mossy!", ("Mossy",))


def test_your_message_goes_out_when_the_model_gets_it_wrong_or_fails(stage):
    sent, _asked, answers = stage
    answers += ["Welcome!", "Welcome 3 times!"]
    chat_bot._first_time(line("hi all", badges=("first",)))
    answers += [chat_ai.AIError("too slow")]
    chat_bot._thanked(StreamEvent("follow", "twitch", "Mossy"))
    assert sent == ["Welcome to the stream, Fern! 🌱", "Thanks for the follow, Mossy! 💚"]


def test_hellos_thanks_levels_and_shoutouts_in_its_own_words(stage):
    sent, asked, answers = stage
    level_twelve()
    answers += ["Sprout Fern! That boss is waiting, welcome in!"]
    chat_bot._first_time(line("love this boss", badges=("first",)))
    assert "love this boss" in asked[-1][1]
    answers += ["Juniper just raided us, make room everyone!"]
    chat_bot._thanked(StreamEvent("raid", "twitch", "Juniper", amount=48))
    assert "48 viewers" in asked[-1][0]
    answers += ["Look at Sprout Fern go, level 13!"]
    chat_bot.add_xp("twitch:7", 800, "Fern")
    answers += ["Rowan is great, go say hi!"]
    chat_bot.heard(line("!so @Rowan", "Moplet", "1", ("broadcaster",)), taken={})
    assert sent == ["Sprout Fern! That boss is waiting, welcome in!", "Juniper just raided us, make room everyone!",
                    "Look at Sprout Fern go, level 13!", "Rowan is great, go say hi!"]


def test_never_the_same_words_twice(stage):
    sent, _asked, answers = stage
    answers += ["Mossy, thanks a bunch for the follow!", "Pebble, thanks a bunch for the follow!",
                "A new follow from Pebble, hooray!"]
    for name in ("Mossy", "Pebble"):
        chat_bot.RUN.thanked.clear()
        chat_bot._thanked(StreamEvent("follow", "twitch", name))
    assert sent == ["Mossy, thanks a bunch for the follow!", "A new follow from Pebble, hooray!"]


def test_a_free_model_only_adds_a_line_after_yours(stage):
    sent, _asked, answers = stage
    turn_on("local")
    answers += ["Fern is level 99!", "So glad you found our cozy corner!"]
    chat_bot._first_time(line("hi all", badges=("first",)))
    assert sent == ["Welcome to the stream, Fern! 🌱 So glad you found our cozy corner!"]
    assert not chat_ai.GATE.busy


def test_links_in_your_message_stay(stage):
    sent, _asked, answers = stage
    answers += ["Rowan is lovely, go say hi!"]
    chat_bot._send_now(chat_bot._in_own_words("Go see Rowan at https://twitch.tv/rowan", "twitch", ("Rowan",)), ())
    assert sent == ["Rowan is lovely, go say hi! https://twitch.tv/rowan"]


def test_a_rush_gets_your_words(stage):
    chat_ai._VOICING[0] = chat_ai.VOICE_MOST
    assert chat_ai.own_words(chat_ai.load(), "", "Hi Fern!", ("Fern",)) == "" and not stage[1]


def test_a_question_waits_for_a_message_being_worded_not_for_another_question():
    gate = chat_ai._Gate()
    assert gate.wait_take(0, brief=True)
    assert gate.take("a", 100.0, 30) == "wait"
    gate.done()
    assert gate.take("b", 200.0, 30) is True
    assert gate.take("c", 300.0, 30) is False


def test_answers_know_the_viewer_and_use_their_title(stage):
    sent, asked, answers = stage
    level_twelve()
    answers += ["Fern, a level 12 Sprout and still growing!"]
    chat_bot.heard(line("@sproutbot what level am I?"), taken={})
    assert "level 12, with the title Sprout" in asked[-1][0] and "340 Leaves" in asked[-1][0]
    assert sent == ["Sprout @Fern a level 12 Sprout and still growing!"]


@pytest.mark.parametrize(("ask", "wrong", "right"), [
    ("@sproutbot what level am I?", "You're level 10", "You're level 12 and your title is Sprout."),
    ("@sproutbot how many leaves do I have", "About 9000", "You have 340 Leaves."),
    ("@sproutbot how long has the stream been live", "3 hours", "The stream has been live for 1h 6m."),
    ("@sproutbot what game is this?", "It's Celeste!", "It's Hollow Knight."),
    ("@sproutbot do you have a discord?", "No I don't", "Type !discord in chat for that."),
])
def test_a_wrong_answer_to_something_known_is_put_right(stage, ask, wrong, right):
    sent, _asked, answers = stage
    level_twelve()
    chat_bot.RUN.info["twitch"] = {"game": "Hollow Knight"}
    answers += [wrong]
    chat_bot.heard(line(ask), taken={})
    assert sent == [f"Sprout @Fern {right}"]


def test_the_smallest_free_model_is_not_asked_what_is_already_known(stage):
    sent, asked, answers = stage
    level_twelve()
    turn_on("local", model=chat_ai.SMALL_MODEL)
    chat_bot.heard(line("@sproutbot what's my title?"), taken={})
    assert sent == ["Sprout @Fern You're level 12 and your title is Sprout."] and not asked
    # the one a fresh setup starts with says it its own way, and is put right when it gets it wrong
    turn_on("local")
    chat_ai.GATE.last = -1e9
    chat_ai.GATE.viewer.clear()
    answers += ["Level 12, and they call you Sprout around here."]
    chat_bot.heard(line("@sproutbot what's my title?"), taken={})
    assert sent[-1] == "Sprout @Fern Level 12, and they call you Sprout around here." and len(asked) == 1


def test_knows_your_viewers_can_be_off(stage):
    sent, asked, answers = stage
    level_twelve()
    turn_on("openai", knows=False)
    answers += ["No idea!"]
    chat_bot.heard(line("@sproutbot what level am I?"), taken={})
    assert "level 12" not in asked[-1][0] + asked[-1][1] and sent == ["Sprout @Fern No idea!"]


def _tick_with(message):
    from sprigcast.chat.feed import FEED

    chat_bot.RUN.newest = time.monotonic() - 0.001
    FEED.push(message)
    chat_bot.tick(time.monotonic())


def test_a_hello_and_an_answer_are_one_message(stage):
    sent, asked, answers = stage
    answers += ["Welcome in! It's a bug hunt tonight."]
    _tick_with(line("@sproutbot what's going on", badges=("first",)))
    assert sent == ["@Fern Welcome in! It's a bug hunt tonight."] and "Welcome to the stream, Fern!" in asked[-1][0]


def test_the_hello_still_goes_out_when_the_answer_fails_or_is_skipped(stage):
    sent, _asked, answers = stage
    answers += [chat_ai.AIError("too slow")]
    _tick_with(line("@sproutbot hi there", badges=("first",)))
    chat_ai.GATE.last = time.monotonic() + 100  # asked again too soon
    _tick_with(line("@sproutbot hi there", "Mossy", "8", ("first",)))
    assert sent == ["Welcome to the stream, Fern! 🌱", "Welcome to the stream, Mossy! 🌱"]


def test_a_free_model_answers_after_your_hello(stage):
    sent, asked, answers = stage
    turn_on("local")
    answers += ["It's a bug hunt tonight."]
    _tick_with(line("@sproutbot what's going on", badges=("first",)))
    assert sent == ["Welcome to the stream, Fern! 🌱 It's a bug hunt tonight."] and len(asked) == 1


# One owner per message (user 2026-12-22 "main thing is to not have overlaps") ------------------------------------

def test_hi_bot_gets_one_message_even_when_the_chat_bot_keeps_its_hellos(stage):
    sent, _asked, answers = stage
    turn_on("openai", voice={"enabled": False})
    answers += ["Welcome in, happy you're here!"]
    _tick_with(line("hi @sproutbot", badges=("first",)))
    assert sent == ["@Fern Welcome in, happy you're here!"]


@pytest.mark.parametrize("message_on", [True, False])
@pytest.mark.parametrize("ai_on", [True, False])
def test_every_message_has_one_sender(stage, message_on, ai_on):
    sent, _asked, _answers = stage  # (the model says nothing: your words go out)
    data = chat_bot.load()
    for key in ("first", "thanks", "streak"):
        data[key]["enabled"] = message_on
    for place in data["levels"]["platforms"].values():
        place["announce"] = message_on
    chat_bot.save(data, {})
    turn_on("openai", voice={"enabled": ai_on})
    one = [1] if message_on else [0]  # its switch decides if it goes out, whoever sends it
    counts = []
    for moment in (lambda: _tick_with(line("good evening all", badges=("first",))),
                   lambda: chat_bot._thanked(StreamEvent("follow", "twitch", "Mossy")),
                   lambda: chat_bot.add_xp("twitch:9", chat_levels.total(3, data["levels"]), "Pebble")):
        sent.clear()
        moment()
        counts.append(len(sent))
    assert counts == one * 3
    sent.clear()
    chat_bot.heard(line("!so Rowan", "Moplet", "1", ("moderator",)), taken={})
    assert len(sent) == 1


def test_the_chat_bot_keeps_what_the_ai_did_not_take(stage):
    turn_on("openai", places=["twitch"], voice={"enabled": True, "raid": False})
    assert chat_bot.ai_took("first") == ("twitch",)  # Kick is still its own
    assert chat_bot.ai_took("raid") == () and chat_bot.ai_took("follow") == ("twitch",)
    turn_on("openai", places=list(chat_bot.SAY_PLACES))
    assert set(chat_bot.ai_took("first")) == set(chat_bot.SAY_PLACES)


def row(kind):
    return next(r for r in chat_bot.messages() if r["kind"] == kind)


def test_each_message_has_its_own_switch_sender_and_words(stage):
    """The Chat window's Messages page: one row, one sender."""
    sent, asked, _answers = stage
    turn_on("openai", voice={"enabled": False})
    data = chat_bot.load()
    data["thanks"]["enabled"] = False
    chat_bot.save(data, {})
    assert [r["kind"] for r in chat_bot.messages()] == [k for k, _name in chat_bot.MESSAGES]
    raid = chat_bot.set_message("raid", on=True, by="ai", words="Hi raiders from {user}!")
    assert (raid["on"], raid["by"], raid["words"], raid["why"]) == (True, "ai", "Hi raiders from {user}!", "")
    assert not row("follow")["on"] and row("follow")["by"] == row("first")["by"] == "bot"  # only the one you changed
    chat_bot._thanked(StreamEvent("follow", "twitch", "Mossy"))
    assert sent == []
    chat_bot._thanked(StreamEvent("raid", "twitch", "Mossy", amount=12))
    assert sent == ["Hi raiders from Mossy!"] and asked  # asked the AI, which had no answer
    asked.clear()
    chat_bot.set_message("raid", by="bot")
    chat_bot.RUN.thanked.clear()
    chat_bot._thanked(StreamEvent("raid", "twitch", "Rowan"))
    assert sent[1:] == ["Hi raiders from Rowan!"] and not asked
    assert not chat_ai.load()["voice"]["enabled"]  # the last one went back
    assert not chat_bot.set_message("raid", on=False)["on"] and not chat_bot.load()["thanks"]["enabled"]


def test_a_row_says_why_it_does_not_go_as_picked(stage):
    chat_bot.set_message("first", by="ai")
    chat_ai.save({**chat_ai.load(), "enabled": False})
    assert row("first")["why"] == "ai_off" and row("first")["by"] == "ai"  # your pick is kept; the Chat Bot sends it
    data = chat_bot.load()
    data["levels"]["enabled"], data["commands"] = False, []
    chat_bot.save(data, {})
    assert row("levels")["why"] == "levels_off" and row("shoutouts")["why"] == "no_command"
    assert not row("shoutouts")["on"] and chat_bot.set_message("shoutouts", on=True)["on"]
    assert [c["name"] for c in chat_bot.load()["commands"]] == ["so"]
    chat_bot.set_message("shoutouts", on=False, words="Go see {target}!")
    assert not chat_bot.load()["commands"][0]["enabled"] and row("shoutouts")["words"] == "Go see {target}!"
    data = chat_bot.load()
    data["enabled"] = False
    chat_bot.save(data, {})
    assert row("first")["why"] == "bot_off"
    with pytest.raises(ValueError):
        chat_bot.set_message("nope", on=True)


def test_who_places_and_waits_are_set_once(stage):
    before = chat_bot.load()["commands"]
    kept = chat_bot.set_shared(who="subscribers", places=["twitch", "kick"], cooldown_s=12, viewer_cooldown_s=45)
    assert kept == chat_bot.shared() == {"who": "subscribers", "places": ["twitch", "kick"], "cooldown_s": 12,
                                         "viewer_cooldown_s": 45}
    ai = chat_ai.load()
    assert (ai["who"], ai["places"], ai["cooldown_s"]) == ("subscribers", ["twitch", "kick"], 45)
    assert chat_bot.load()["commands"] == before  # the ones you have keep their own
    chat_bot.set_shared(cooldown_s=20)
    assert chat_ai.load()["cooldown_s"] == 45


def test_join_in_leaves_what_the_chat_bot_answered(stage, monkeypatch):
    monkeypatch.setattr(chat_ai.random, "random", lambda: 0.0)
    turn_on("openai", join={"enabled": True, "asks": False})
    _tick_with(line("hey everyone good evening", badges=("first",)))  # got a hello
    _tick_with(line("gg that was close !discord", "Mossy", "8"))  # got the command's answer
    assert chat_ai.join_pick(time.monotonic(), set(), {"sproutbot"}) is None
    _tick_with(line("that boss looks really hard", "Pebble", "9"))
    assert chat_ai.join_pick(time.monotonic(), set(), {"sproutbot"})[2] == "Pebble"


def test_what_the_ai_said_is_not_a_command_from_you(stage):
    sent, _asked, _answers = stage
    chat_ai.said("Try !discord for that")
    own = ChatMessage(platform="twitch", user="moplet", text="Try !discord for that", badges=("broadcaster",),
                      ignored="own")
    assert chat_bot.heard(own, taken={}) == "" and not sent


def test_small_models_get_tidied(monkeypatch):
    assert chat_ai.tidy("Here's a short recap: the boss won again", 30, 200) == "the boss won again"
    assert chat_ai.tidy("I'll keep the conversation going without giving links", 30, 200) == ""
    assert chat_ai._points("Here are the points:\n* one\n2. two\n- three\n") == ["- one", "- two", "- three"]
    for n in range(24):
        chat_ai.hear(line(f"that boss is so hard number {n}", "Fern"))
    said = ("- Fern's Favorite: Fern likes when that boss is hard\n- Damage maxes out around forever\n"
            "- that boss is so hard number 3\n- Is the boss hard?")
    monkeypatch.setattr(chat_ai, "ask", lambda *a, **k: said)
    chat_ai._UNLEARNED[0] = 24
    assert [(n["about"], n["text"]) for n in chat_ai.learn()] == [("twitch:fern", "Fern likes when that boss is hard")]


def test_a_long_persona_never_cuts_off_the_question(monkeypatch):
    from sprigcast import slothbloom_ai

    bodies = []
    monkeypatch.setattr(slothbloom_ai, "_call", lambda path, body, wait: (bodies.append(body), (200, {"text": "ok"}))[1])
    slothbloom_ai.ask("reply", "persona " + "x" * 6000 + " the end", "hi", 30, 12)
    system = bodies[0]["system"]
    assert len(system) == 4000 and system.startswith("persona") and system.endswith("the end")


def test_lines_from_the_chat_feed_reach_the_summary(stage):
    """The feed stamps lines by another clock than the summary reads (0.7 up to 2026-12-22): every summary, !recap and
    Join In found no lines in the last minutes."""
    _tick_with(line("that boss is so hard"))
    assert chat_ai.transcript(30) == ["Fern: that boss is so hard"]


def test_a_reply_sees_the_chat_around_it_and_what_it_just_answered(stage, monkeypatch):
    """(user 2026-12-24 "the AI response is lacking does not have any life behind it and sounds confusing at times")
    each answer used to see only its own line, so "why though" meant nothing to it."""
    sent, asked, answers = stage
    turn_on("local", cooldown_s=5)
    for user, text in (("Moss", "told you the farm is cursed"), ("Ash", "nacho is standing in the rain again")):
        chat_ai.hear(line(text, user=user, uid=user.lower()))
    answers[:] = ["fishing. the mines can wait", "because the mines are cursed, ask Moss"]
    first = line("@sproutbot mines or fishing today?")
    chat_ai.hear(first)
    chat_bot.heard(first, now=1000.0, taken={})
    system, words, turns = asked[-1]
    assert "Moss: told you the farm is cursed" in words and "Ash: nacho is standing in the rain again" in words
    assert words.count("mines or fishing today?") == 1 and words.endswith("Your reply to Fern:") and turns == ()
    assert chat_ai.STYLE in system and "one short, kind sentence" not in system
    chat_bot.heard(line("@sproutbot why though"), now=1100.0, taken={})
    assert asked[-1][2] == (("Fern says to you: @sproutbot mines or fishing today?", "fishing. the mines can wait"),)
    assert sent[-1].endswith("because the mines are cursed, ask Moss")
    # another viewer's talk with the bot isn't theirs, and an old one isn't the same conversation any more
    assert chat_ai.talk_with("twitch:moss", "Moss") == ()
    monkeypatch.setattr(chat_ai, "TALK_S", -1.0)
    assert chat_ai.talk_with("twitch:7", "Fern") == ()


def test_a_small_model_is_asked_only_the_line(stage, monkeypatch):
    """A 1B model shown the chat answered whoever spoke last in it, not the viewer who asked (tried 2026-12-24)."""
    _sent, asked, answers = stage
    turn_on("local", model=chat_ai.SMALL_MODEL)
    chat_ai.hear(line("told you the farm is cursed", user="Moss", uid="moss"))
    answers[:] = ["fishing, easy"]
    chat_bot.heard(line("@sproutbot mines or fishing today?"), now=1000.0, taken={})
    assert asked[-1][1] == "Fern says to you: @sproutbot mines or fishing today?"
    for name, follows in (("llama3.2:1b", False), ("gemma3:1b", False), ("qwen2.5:0.5b", False), ("qwen3:1.7b", False),
                          ("llama3.2:3b", True), ("llama3.2", True), ("gemma3:4b", True), ("gemma4:e2b", True),
                          ("mistral-nemo:12b", True), ("qwen3:32b", True)):
        assert chat_ai.follows_chat({"provider": "local", "model": name}) is follows, name


def test_the_starting_persona_is_swapped_for_the_livelier_one_and_yours_is_kept():
    old = chat_ai.clean({"persona": chat_ai.OLD_PERSONA}, chat_ai.PLACES, chat_ai.WHO)
    assert old["persona"] == chat_ai.PERSONA
    mine = chat_ai.clean({"persona": "You are {bot}, a grumpy wizard."}, chat_ai.PLACES, chat_ai.WHO)
    assert mine["persona"] == "You are {bot}, a grumpy wizard."
    said = chat_ai.persona_for(mine, "Sprout", "moplet")
    assert said.startswith("You are Sprout, a grumpy wizard.") and said.endswith(chat_ai.STYLE)


def test_it_never_says_it_is_a_person_or_the_streamer(stage):
    """Tried 2026-12-24: told "you're just a bot", a 1B model answered "I'm not a bot, I'm just the streamer"."""
    sent, asked, answers = stage
    for said in ("I'm not a bot, I'm just the streamer, Sprout!", "Nope, I am a real person", "trust me, not a bot"):
        assert chat_ai.tidy(said, 30, 200) == ""
    assert chat_ai.tidy("Yep, I'm a bot. Not a farmer though!", 30, 200)
    turn_on("local", model=chat_ai.SMALL_MODEL)
    chat_bot.heard(line("@sproutbot you're just a bot you don't know farming"), taken={})
    assert sent == ["@Fern Yep, I'm the stream's AI chat bot."] and not asked  # the smallest model isn't even asked
    turn_on("openai")
    chat_ai.GATE.last = -1e9
    chat_ai.GATE.viewer.clear()
    answers += ["Me? I'm not a bot, promise."]
    chat_bot.heard(line("@sproutbot are you a bot?"), taken={})
    assert sent[-1] == "@Fern Yep, I'm the stream's AI chat bot."


def test_a_partner_line_goes_out_as_it_is_while_the_ai_words_the_others(stage, monkeypatch):
    """(Dew 2027-01-01) KeyError 'partners' in voice_wants: the "your critter grew" line was never said."""
    from sprigcast import partners

    sent, asked, _answers = stage
    grew = []
    monkeypatch.setattr(partners, "ON_GROW", {"test": lambda *a: grew.append(a)})
    monkeypatch.setattr(partners, "_stream_start", lambda: None)
    monkeypatch.setattr(partners.PARTNERS, "feed", lambda *a: [
        ("grew", {"name": "Fern", "old": "Moplet", "new": "Mosslow", "level": 16, "num": 2, "glimmer": False})])
    chat_bot._feed_partner("twitch:7", 5, "twitch")
    assert len(sent) == 1 and "Mosslow" in sent[0] and not asked
    assert grew == [("twitch:7", "Fern", 2, False)]

    def broken(words):
        raise KeyError("partners")

    partners.feed("twitch:7", 5, broken)  # a line that fails: the grow alert still plays
    assert len(grew) == 2


def test_every_thank_you_kind_has_its_own_ai_switch():
    turn_on("openai")
    assert set(chat_bot.THANKS_KINDS) <= set(chat_ai.VOICE)
    assert not chat_ai.voice_wants("a kind nobody listed", "twitch")
