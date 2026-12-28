"""Going live: the Go Live row in Messages (a chat line on each place), the post in your Discord through a webhook
kept in the credential store, and Sent By's third pick, Off."""

from __future__ import annotations

import pytest

from sprigcast import chat_bot, chat_extras
from sprigcast.core import workers
from sprigcast.output import keys


@pytest.fixture
def live(monkeypatch):
    store, sent, posts = {}, [], []
    monkeypatch.setattr(keys, "set_key", lambda ref, key: store.__setitem__(ref, key) if key else store.pop(ref, None))
    monkeypatch.setattr(keys, "get_key", lambda ref: store.get(ref))
    monkeypatch.setattr(workers, "run", lambda job, *args, name="": job(*args))
    monkeypatch.setattr(chat_bot, "_channel", lambda place: {"twitch": "fern", "youtube": "vid123"}.get(place, ""))
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"twitch", "youtube"})
    monkeypatch.setattr(chat_bot, "_info_lookup", lambda places, video: chat_bot.RUN.info.update(
        {p: {"title": "Cozy garden build", "game": "Stardew Valley"} for p in places}))
    monkeypatch.setattr(chat_bot, "_send_now", lambda text, places, *a: sent.append((text, tuple(places))))
    monkeypatch.setattr(chat_bot, "discord_post", lambda words: posts.append(words))
    monkeypatch.setattr(chat_bot, "_DISCORD_LAST", [-1e9])
    chat_bot.RUN.reset()
    chat_bot.save(chat_bot.defaults(), taken={})
    return store, sent, posts


def _row(kind):
    return next(r for r in chat_bot.messages() if r["kind"] == kind)


def test_the_go_live_row_is_off_until_turned_on_and_only_the_chat_bot_sends_it(live):
    _, sent, posts = live
    row = _row("live")
    assert (row["name"], row["on"], row["sent_by"], row["ai_ok"], row["by"]) == ("Go Live", False, "off", False, "bot")
    chat_bot._say_live(chat_bot.load())
    assert sent == [] and posts == []
    with pytest.raises(ValueError, match="Only the Chat Bot"):
        chat_bot.set_message("live", by="ai")
    assert chat_bot.set_message("live", on=True, by="bot")["sent_by"] == "bot"
    chat_bot._say_live(chat_bot.load())
    assert sent == [("We're live! Cozy garden build", ("twitch",)), ("We're live! Cozy garden build", ("youtube",))]
    assert chat_bot.set_message("live", words="Now live with {game}!")["words"] == "Now live with {game}!"
    assert chat_bot.set_message("live", words="")["words"] == chat_bot.LIVE_TEXT  # emptied: its own words again


def test_sent_by_off_turns_a_row_off_and_keeps_its_words_and_sender(live):
    chat_bot.set_message("first", on=True, words="Welcome in, {user}!")
    assert _row("first")["sent_by"] == "bot"
    row = chat_bot.set_message("first", by="off")
    assert (row["on"], row["sent_by"], row["words"], row["by"]) == (False, "off", "Welcome in, {user}!", "bot")
    assert chat_bot.set_message("first", on=True, by="bot")["sent_by"] == "bot"
    with pytest.raises(ValueError):
        chat_bot.set_message("first", by="everyone")


def test_only_places_you_are_live_on_get_the_line(live, monkeypatch):
    _, sent, _ = live
    chat_bot.set_message("live", on=True)
    monkeypatch.setattr(chat_extras, "live_places", lambda: {"youtube"})
    chat_bot._say_live(chat_bot.load())
    assert [places for _, places in sent] == [("youtube",)]


def test_the_discord_post_says_where_to_watch_and_never_pings_twice_for_one_stream(live):
    _, sent, posts = live
    data = chat_bot.load()
    data["discord"]["enabled"] = True
    chat_bot.save(data, taken={})
    chat_bot._say_live(chat_bot.load())
    assert posts == ["fern is live: Cozy garden build https://twitch.tv/fern https://youtube.com/watch?v=vid123"]
    assert sent == []  # the chat line has its own switch
    chat_bot._say_live(chat_bot.load())  # the stream dropped and came back
    assert len(posts) == 1


def test_the_webhook_is_kept_in_the_credential_store_and_must_be_discords(live):
    store, _, _ = live
    assert not chat_bot.has_discord_webhook()
    for bad in ("http://discord.com/api/webhooks/1/abc", "https://example.com/api/webhooks/1/abc",
                "https://discord.com.evil.example/api/webhooks/1/abc", "https://discord.com/channels/1/2", "hello"):
        with pytest.raises(ValueError, match="Discord webhook"):
            chat_bot.set_discord_webhook(bad)
    chat_bot.set_discord_webhook("  https://discord.com/api/webhooks/123/secret-token  ")
    assert chat_bot.has_discord_webhook() and store == {chat_bot.DISCORD_KEY: "https://discord.com/api/webhooks/123/secret-token"}
    assert "secret-token" not in str(chat_bot.load())  # never in the settings file
    chat_bot.set_discord_webhook("")
    assert not chat_bot.has_discord_webhook() and store == {}


def test_a_post_without_a_webhook_says_so_in_plain_words(live, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(keys, "get_key", lambda ref: None)
    with pytest.raises(ValueError, match="Add your Discord webhook"):
        chat_bot.discord_post("hello")
