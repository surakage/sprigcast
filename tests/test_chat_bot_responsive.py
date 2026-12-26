"""The Chat Bot feels responsive to chat (user 2026-12-19, 24/7 stream "begin"): Says phrases, a first-time hello
and thank-yous for stream events. Each is off until turned on."""

from __future__ import annotations

import pytest

from sprigcast import chat_bot, chat_extras, plugin_hooks
from sprigcast.chat import ChatMessage
from sprigcast.events import StreamEvent


@pytest.fixture
def sent(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": lines.append(
        (text, tuple(places))))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, as_bot=True, what="": lines.append(
        (text, tuple(places))))
    from sprigcast.core import workers

    monkeypatch.setattr(workers, "run", lambda fn, *a, name="": fn(*a))
    return lines


@pytest.fixture
def live(monkeypatch):
    state = {"stream": 1.0, "record": None}
    monkeypatch.setattr(plugin_hooks, "output_since", lambda what: state.get(what))
    monkeypatch.setattr(chat_bot, "bot_names", lambda: {"sproutbot"})
    monkeypatch.setattr(chat_bot, "_channel", lambda platform: "me")
    monkeypatch.setattr(chat_bot, "owners", lambda now=None: {"twitch": "twitch:me", "kick": "kick:me"})
    return state


def msg(text, user="Fern", user_id="u1", platform="twitch", badges=(), ignored=""):
    return ChatMessage(platform=platform, user=user, text=text, user_id=user_id, badges=tuple(badges),
                       ignored=ignored)


def setup(commands=(), **top):
    data = chat_bot.defaults()
    data["commands"] = [{"cooldown_s": 0, "viewer_cooldown_s": 0, **c} for c in commands]
    data.update(top)
    return chat_bot.save(data, taken={})


def test_a_says_phrase_answers_a_plain_line(sent, live):
    data = setup([{"name": "free", "reply": "Yes, SprigCast is free!", "says": ["Is it FREE?", "is it free", ""],
                   "says_cooldown_s": 30}])
    assert data["commands"][0]["says"] == ["is it free"]  # plain words, once
    assert chat_bot.heard(msg("hey, is it free??"), now=10.0, taken={}) == "Yes, SprigCast is free!"
    assert chat_bot.heard(msg("is it free", user_id="u2"), now=20.0, taken={}) == ""  # its own cooldown
    assert chat_bot.heard(msg("is it free", user_id="u2"), now=41.0, taken={})
    assert chat_bot.heard(msg("is it freely"), now=100.0, taken={}) == ""  # whole words only
    assert chat_bot.heard(msg("is it free", user="SproutBot"), now=200.0, taken={}) == ""  # a bot
    assert chat_bot.heard(msg("is it free", ignored="listed"), now=300.0, taken={}) == ""  # the Ignore List
    assert chat_bot.heard(msg("is it free", user="me"), now=400.0, taken={}) == ""  # your own line
    assert chat_bot.heard(msg("!free"), now=500.0, taken={}) == "Yes, SprigCast is free!"  # the ! still works
    assert len(sent) == 3
    assert chat_bot.try_line("so is it free")["reply"] == "Yes, SprigCast is free!"


def test_no_says_phrases_means_plain_lines_are_left_alone(sent, live):
    setup([{"name": "free", "reply": "Yes!"}])
    assert chat_bot.heard(msg("is it free"), now=1.0, taken={}) == "" and sent == []


def test_a_first_time_chatter_gets_one_hello_per_account(sent, live, monkeypatch):
    setup(first={"enabled": True, "text": "Welcome, {user}! Try !walk"})
    chat_bot._first_time(msg("hi", badges=("first",)))
    chat_bot._first_time(msg("hi again", badges=("first",)))
    assert sent == [("Welcome, Fern! Try !walk", ("twitch",))]
    chat_bot._first_time(msg("hi", user="Moss", user_id="u2"))  # Twitch says Moss has chatted here before
    chat_bot._first_time(msg("hi", user="Kit", user_id="k1", platform="kick"))  # never seen on Kick
    chat_bot._first_time(msg("hi", user="Kit", user_id="k1", platform="kick"))
    assert [t for t, _ in sent] == ["Welcome, Fern! Try !walk", "Welcome, Kit! Try !walk"]
    monkeypatch.setattr(chat_bot, "owners", lambda now=None: {"twitch": "twitch:other"})
    chat_bot._first_time(msg("hi", badges=("first",)))  # another account: its own first lines
    assert len(sent) == 3
    live["stream"] = None
    chat_bot._first_time(msg("hi", user="Ash", user_id="a1", badges=("first",)))  # not live: quiet
    assert len(sent) == 3


def test_the_first_time_hello_is_off_until_turned_on(sent, live):
    setup()
    chat_bot._first_time(msg("hi", badges=("first",)))
    assert sent == [] and chat_extras.first_time("twitch:me", "twitch:u9", known=True) is False


def test_thank_yous_for_stream_events(sent, live):
    setup()
    chat_bot._thanked(StreamEvent("follow", "twitch", user="Fern"))
    assert sent == []  # off by default
    setup(thanks={"enabled": True, "raid": "Thanks for the raid, {user}, and your {amount} raiders!", "cheer":
                  "Thanks for the {what}, {user}!", "follow": ""})
    chat_bot._thanked(StreamEvent("follow", "twitch", user="Fern"))  # no words for follows
    chat_bot._thanked(StreamEvent("raid", "twitch", user="Moss", amount=12))
    chat_bot._thanked(StreamEvent("cheer", "kick", user="Kit", money="100 Kicks"))
    chat_bot._thanked(StreamEvent("cheer", "kick", user="Kit2", money="5 Kicks"))  # the same kind too soon
    chat_bot._thanked(StreamEvent("sub", "twitch", user="Ash", test=True))  # a test from Simulate
    assert sent == [("Thanks for the raid, Moss, and your 12 raiders!", ("twitch",)),
                    ("Thanks for the 100 Kicks, Kit!", ("kick",))]
    chat_bot.RUN.thanked.clear()
    chat_bot._thanked(StreamEvent("gift", "twitch", amount=5))
    assert sent[-1] == ("Thanks for the 5 gifts, someone! 🎁", ("twitch",))


def test_thank_yous_ask_for_stream_events_only_while_on(live):
    from sprigcast.events import EVENTS

    setup(thanks={"enabled": True})
    assert "chat bot thanks" in EVENTS._wants
    setup()
    assert "chat bot thanks" not in EVENTS._wants


# The starter invite in the welcome (user 2026-12-25) --------------------------------------------------------------

INVITE = "Choose a starter critter to walk, fight and catch with you! Type !starter Moplet, !starter Cinderpup or " \
         "!starter Puddlepip."


@pytest.fixture
def book(tmp_path, monkeypatch):
    from sprigcast import partners

    monkeypatch.setattr(partners, "PARTNERS", partners.Partners(tmp_path / "partners.json"))
    monkeypatch.setattr(partners, "_TAKING", {})
    monkeypatch.setattr(partners, "_INVITED", {"stream": None, "keys": set()})
    partners.takes_starters("chat_walkers")
    return partners


def test_a_first_welcome_says_how_to_pick_a_starter(sent, live, book):
    setup(first={"enabled": True, "text": "Welcome, {user}!"})
    book.PARTNERS.choose_starter("twitch:u2", "Moss", 1)
    chat_bot._first_time(msg("hi", badges=("first",)))
    chat_bot._first_time(msg("hi", user="Moss", user_id="u2", badges=("first",)))  # has one: only the welcome
    chat_bot._first_time(msg("!starter moplet", user="Kit", user_id="u3", badges=("first",)))  # picking one now
    assert [t for t, _ in sent] == [f"Welcome, Fern! {INVITE}", "Welcome, Moss!", "Welcome, Kit!"]
    assert max(len(t) for t, _ in sent) < 200  # one YouTube message
    assert book.starters_taken_by() and book.starters_taken_by("chat_walkers")
    assert not book.starters_taken_by("critter_catch")
    book._TAKING.clear()  # no leaf answers !starter
    chat_bot._first_time(msg("hi", user="Ash", user_id="u4", badges=("first",)))
    assert sent[-1][0] == "Welcome, Ash!"


def test_a_welcome_that_ends_on_a_word_gets_a_full_stop_before_the_invite(sent, live, book):
    """(Maple 2026-12-26) "...or see what's on with !schedule Choose a starter critter..." ran together."""
    setup(first={"enabled": True, "text": "Welcome, {user}! See what's on with !schedule"})
    chat_bot._first_time(msg("hi", badges=("first",)))
    assert sent[-1][0] == f"Welcome, Fern! See what's on with !schedule. {INVITE}"
    assert chat_bot._then("Welcome!", "Type !starter.") == "Welcome! Type !starter."  # already ended
    assert chat_bot._then("Welcome 🌱", "Type !starter.") == "Welcome 🌱 Type !starter."
    assert chat_bot._then("Welcome", "") == "Welcome" and chat_bot._then("", "Type !starter.") == "Type !starter."


def test_a_welcome_back_invites_until_they_pick(sent, live, book, monkeypatch):
    setup(streak={"enabled": True, "min": 3, "text": "Welcome back {user}!"})
    monkeypatch.setattr(chat_bot.chat_extras, "first_line", lambda key: 3)
    chat_bot._welcome_back(msg("hi"))
    assert sent[-1][0] == f"Welcome back Fern! {INVITE}"
    chat_bot._welcome_back(msg("hi"))
    assert sent[-1][0] == "Welcome back Fern!"  # once a stream
    live["stream"] = 2.0  # the next stream, still none: again
    chat_bot._welcome_back(msg("hi"))
    assert sent[-1][0].endswith(INVITE)
    live["stream"] = 3.0
    book.PARTNERS.choose_starter("twitch:u1", "Fern", 4)
    chat_bot._welcome_back(msg("hi"))
    assert sent[-1][0] == "Welcome back Fern!"


def test_the_ai_never_rewords_the_invite(sent, live, book, monkeypatch):
    setup(first={"enabled": True, "text": "Welcome, {user}!"})
    monkeypatch.setattr(chat_bot.chat_ai, "voice_wants", lambda kind, place: True)
    monkeypatch.setattr(chat_bot, "_in_own_words", lambda *a, **k: "Hey hey Fern, lovely to see you!")
    chat_bot._first_time(msg("hi", badges=("first",)))
    assert sent == [(f"Hey hey Fern, lovely to see you! {INVITE}", ("twitch",))]
