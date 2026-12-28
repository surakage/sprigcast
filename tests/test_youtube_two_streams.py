"""(Maple 2026-12-20, the 24/7 stream) one YouTube channel live twice, horizontal and vertical (a broadcast and a chat
each): both chats are read, and a reply goes to the chat its line came from."""
from types import SimpleNamespace


from sprigcast import chat_bot
from sprigcast.chat import ChatMessage, moderation


def test_a_reply_goes_to_the_stream_its_line_came_from_and_timers_to_each(monkeypatch):
    sent = []
    monkeypatch.setattr(chat_bot, "bot_account", lambda platform="twitch": "")
    monkeypatch.setattr(chat_bot.time, "sleep", lambda s: None)
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text, as_bot=False: sent.append((platform, channel)))
    monkeypatch.setattr(chat_bot, "_YT_BUDGET", dict(chat_bot._YT_BUDGET, day=""))
    hub = SimpleNamespace(readers={"youtube": SimpleNamespace(video="AAAAAAAAAAA",
                                                              videos=["AAAAAAAAAAA", "BBBBBBBBBBB"])},
                          names=lambda: {})
    monkeypatch.setattr(chat_bot, "_HUB", [hub])
    message = ChatMessage(platform="youtube", user="Fern", text="!uptime", room="BBBBBBBBBBB")
    assert chat_bot.reply_place(message) == "youtube@BBBBBBBBBBB"
    assert chat_bot.reply_place(ChatMessage(platform="kick", user="x", text="y")) == "kick"
    chat_bot._send_now("Live for 3 hours", (chat_bot.reply_place(message),), what="command:uptime")
    assert sent == [("youtube", "BBBBBBBBBBB")]
    sent.clear()
    chat_bot._send_now("Follow the channel!", ("youtube",), what="timer:t1")
    assert sent == [("youtube", "AAAAAAAAAAA"), ("youtube", "BBBBBBBBBBB")]
    assert chat_bot.youtube_budget()["sent"] == 3  # each stream's line counts against the day's YouTube budget


def test_auto_mod_acts_in_the_chat_the_line_was_written_in(monkeypatch):
    from sprigcast.chat import automod

    mod = automod.AutoMod.__new__(automod.AutoMod)
    mod.channel = lambda platform: "AAAAAAAAAAA"
    runs = []
    monkeypatch.setattr("sprigcast.core.workers.run", lambda fn, *args, **kw: runs.append(args))
    mod._run_on_worker(ChatMessage(platform="youtube", user="spam", text="x", room="BBBBBBBBBBB"), "links", "delete", 0)
    mod._run_on_worker(ChatMessage(platform="youtube", user="spam", text="x"), "links", "delete", 0)
    assert [a[-1] for a in runs] == ["BBBBBBBBBBB", "AAAAAAAAAAA"]
