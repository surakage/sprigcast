"""Emote Combo and Emote Pyramid (chat_emote_games.py): whole-chat games played with emotes."""

from __future__ import annotations

from sprigcast import chat_bot, chat_emote_games
from sprigcast.chat import ChatMessage


def msg(text, user="Fern", emote="Kappa", platform="twitch"):
    spans, at = [], 0
    for token in text.split(" "):
        if token == emote:
            spans.append((at, at + len(token) - 1, "25"))
        at += len(token) + 1
    return ChatMessage(platform=platform, user=user, text=text, user_id=user.lower(), emotes=spans)


def play(games, lines, now=0.0):
    out = []
    for n, (user, text) in enumerate(lines):
        out += games.line(msg(text, user), f"twitch:{user.lower()}", user, now + n)
    return out


def both_on(**more):
    games = chat_emote_games.EmoteGames(path=None)
    games.apply({"combo": {"enabled": True, "min": 3, **more}, "pyramid": {"enabled": True}})
    return games


def test_only_a_line_that_is_one_emote_repeated_counts():
    assert chat_emote_games.emote_line(msg("Kappa")) == ("Kappa", 1)
    assert chat_emote_games.emote_line(msg("Kappa Kappa Kappa")) == ("Kappa", 3)
    assert chat_emote_games.emote_line(msg("🦥 🦥")) == ("🦥", 2)
    assert chat_emote_games.emote_line(msg("lol lol lol")) == ("", 0)  # a word, not an emote
    assert chat_emote_games.emote_line(msg("Kappa nice")) == ("", 0) and chat_emote_games.emote_line(msg("")) == ("", 0)


def test_a_combo_is_said_when_it_ends_and_names_everyone_who_joined():
    games = both_on()
    done = play(games, [("Ann", "Kappa"), ("Ben", "Kappa"), ("Ben", "Kappa"), ("Cat", "Kappa"), ("Ann", "Kappa"),
                        ("Dee", "so many")])
    assert len(done) == 1 and done[0]["game"] == "combo" and done[0]["count"] == 4  # Ben's second in a row adds none
    assert set(done[0]["who"].values()) == {"Ann", "Ben", "Cat"}
    assert chat_emote_games.words(done[0], "Leaves") == "🔥 4x Kappa combo from 3 chatters! +10 Leaves each"
    assert play(games, [("Ann", "Kappa"), ("Ben", "Kappa"), ("Cat", "hello")]) == []  # too short
    assert play(games, [("Ann", "Kappa"), ("Ann", "Kappa"), ("Ann", "Kappa"), ("Ann", "x")]) == []  # one viewer alone


def test_a_combo_gone_quiet_ends_on_the_clock_and_off_means_nothing_is_kept():
    games = both_on(prize=0)
    play(games, [("Ann", "Kappa"), ("Ben", "Kappa"), ("Cat", "Kappa")])
    assert games.tick(30.0) == []
    done = games.tick(100.0)
    assert done[0]["place"] == "twitch" and chat_emote_games.words(done[0], "Leaves") == "🔥 3x Kappa combo from 3 chatters!"
    off = chat_emote_games.EmoteGames(path=None)
    assert play(off, [("Ann", "Kappa")] * 5 + [("Ben", "x")]) == [] and off._combo == {} and off._pyramid == {}


def test_one_viewer_builds_a_pyramid_and_anyone_elses_line_breaks_it():
    games = both_on()
    steps = ["Kappa", "Kappa Kappa", "Kappa Kappa Kappa", "Kappa Kappa", "Kappa"]
    done = play(games, [("Ann", s) for s in steps])
    assert done == [{"game": "pyramid", "emote": "Kappa", "width": 3, "key": "twitch:ann", "name": "Ann", "prize": 50}]
    assert chat_emote_games.words(done[0], "Leaves") == "🔺 Ann built a 3-wide Kappa pyramid! +50 Leaves"
    broken = [("Ann", steps[0]), ("Ann", steps[1]), ("Ben", "Kappa"), ("Ann", steps[2]), ("Ann", steps[3]), ("Ann", steps[4])]
    assert [d for d in play(games, broken) if d["game"] == "pyramid"] == []
    assert play(games, [("Ann", "Kappa"), ("Ann", "Kappa Kappa"), ("Ann", "Kappa")]) == []  # 2 wide: under the least
    skipped = [("Ann", "Kappa"), ("Ann", "Kappa Kappa Kappa"), ("Ann", "Kappa Kappa"), ("Ann", "Kappa")]
    assert play(games, skipped) == []


def test_settings_are_kept_and_tidied(tmp_path):
    games = chat_emote_games.EmoteGames(path=tmp_path / "emote-games.json")
    games.apply({"combo": {"enabled": True, "min": 1, "prize": -5}, "pyramid": {"min": 99}, "nothing": {}})
    again = chat_emote_games.EmoteGames(path=tmp_path / "emote-games.json").get()
    assert again == {"combo": {"enabled": True, "min": 3, "prize": 0}, "pyramid": {"enabled": False, "min": 10, "prize": 50}}


def test_the_chat_bot_says_it_and_pays_the_prize(monkeypatch):
    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": lines.append(text))
    monkeypatch.setattr(chat_bot, "owners", lambda: {"twitch": "twitch:me"})
    monkeypatch.setitem(chat_emote_games._ONE, "it", both_on())
    chat_bot.RUN.reset()
    data = chat_bot.defaults()
    data["points"]["enabled"] = True
    chat_bot.save(data, taken={})
    for n, user in enumerate(("Ann", "Ben", "Cat")):
        chat_bot.heard(msg("Kappa", user), now=float(n))
    chat_bot.heard(msg("that was fun", "Dee"), now=4.0)
    assert lines == ["🔥 3x Kappa combo from 3 chatters! +10 Leaves each"]
    assert [chat_bot.points_of(f"twitch:{n}") for n in ("ann", "ben", "cat", "dee")] == [10, 10, 10, 0]
