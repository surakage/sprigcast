"""Auto Mod (chat/automod.py): spam bots banned at once, blocked words and sites, the spam checks, who is never touched,
the safety limits, and nothing but the rule and place in the log."""

import logging

from sprigcast.chat import ChatMessage, automod


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _mod(**settings):
    clock = Clock()
    mod = automod.AutoMod(path=None, clock=clock)
    mod.apply({"on": True, **settings}, save=False)
    done = []
    mod.run = lambda message, rule, action, seconds: done.append((rule, action, seconds))
    return mod, done, clock


def _line(text, platform="twitch", user="viewer1", user_id="u1", badges=()):
    return ChatMessage(platform=platform, user=user, text=text, user_id=user_id, id="m1", badges=badges)


def test_a_spam_bot_is_banned_at_once_on_every_place():
    mod, done, _ = _mod(act=True)
    for place in ("twitch", "youtube", "kick"):
        line = _line("Best viewers on streamboo .com", platform=place, user_id=place)
        assert mod.check(line) == "bot"
        assert line.ignored == "auto mod"  # kept off chat on stream and out of plugins
    assert done == [("bot", "ban", 0)] * 3


def test_watching_only_acts_on_no_one():
    mod, done, _ = _mod()
    line = _line("free twitch viewers here")
    assert mod.check(line) == "bot" and line.ignored == "auto mod"
    assert done == [] and mod.status()["matched"] == 1 and mod.status()["rules"] == {"bot": 1}


def test_off_checks_nothing():
    mod, done, _ = _mod(on=False, act=True)
    line = _line("free twitch viewers here")
    assert mod.check(line) == "" and line.ignored == "" and done == []


def test_blocked_words_and_sites_get_the_everyday_action():
    mod, done, _ = _mod(act=True, action="timeout", timeout_s=120, words=["badword", "spam*"], sites=["bad.example"])
    assert mod.check(_line("you BADWORD", user_id="a")) == "word"
    assert mod.check(_line("spammer here", user_id="b")) == "word"
    assert mod.check(_line("go to https://www.shop.bad.example/x", user_id="c")) == "site"
    assert mod.check(_line("a badwordy thing", user_id="d")) == ""  # whole words only
    assert done == [("word", "timeout", 120), ("word", "timeout", 120), ("site", "timeout", 120)]


def test_owner_mods_vips_bots_and_events_are_never_touched():
    mod, done, _ = _mod(act=True, words=["badword"])
    for badges in (("broadcaster",), ("moderator",), ("vip",)):
        assert mod.check(_line("badword", badges=badges)) == ""
    event = _line("badword")
    event.notice = True
    assert mod.check(event) == ""
    nightbot = _line("free twitch viewers", user="Nightbot")
    nightbot.ignored = "bot"  # the Ignore List marked it a known chat bot
    assert mod.check(nightbot) == ""
    assert mod.check(_line("badword", badges=("subscriber",))) == "word"
    mod.apply({"trust_subs": True}, save=False)
    assert mod.check(_line("badword", badges=("subscriber",), user_id="u2")) == ""
    assert len(done) == 1


def test_the_spam_checks():
    mod, _, clock = _mod(rules={"links": True, "caps": True, "letters": True, "long": True, "repeat": True},
                         max_links=1, max_length=60)
    assert mod.rules_for("see a.com and b.com") == ["links"]
    assert mod.rules_for("WHY IS EVERYONE SHOUTING HERE") == ["caps"]
    assert mod.rules_for("LOL ok") == []  # too few letters to judge
    assert mod.rules_for("hiiiiiiiiiiiiiiiii") == ["letters"]
    assert mod.rules_for("word " * 20) == ["long"]
    for _ in range(2):
        assert mod.check(_line("same thing")) == ""
    assert mod.check(_line("same  THING")) == "repeat"
    clock.now += 120  # the window passed
    assert mod.check(_line("same thing", user_id="u9", user="viewer9")) == ""


def test_a_first_time_chatters_link():
    mod, _, _ = _mod(rules={"first_link": True})
    assert mod.check(_line("hi www.thing.com", badges=("first",))) == "first_link"
    assert mod.check(_line("hi www.thing.com")) == ""  # Twitch says when it's a first message
    assert mod.check(_line("look thing.com", platform="kick", user="newbie")) == "first_link"
    assert mod.check(_line("hello", platform="kick", user="regular")) == ""
    assert mod.check(_line("look thing.com", platform="kick", user="regular")) == ""


def test_someone_who_keeps_at_it_is_timed_out():
    mod, done, clock = _mod(act=True, action="delete", words=["badword"], cooldown_s=10)
    for _ in range(3):
        mod.check(_line("badword"))
        clock.now += 11
    assert done == [("word", "delete", 0), ("word", "delete", 0), ("word", "timeout", 600)]


def test_at_most_so_many_actions_a_minute_and_one_a_chatter():
    mod, done, clock = _mod(act=True, words=["badword"], per_minute=2, offender_timeout=False)
    mod.check(_line("badword", user_id="a"))
    mod.check(_line("badword", user_id="a"))  # the same chatter again at once: held back
    mod.check(_line("badword", user_id="b"))
    mod.check(_line("badword", user_id="c"))  # a third in a minute: held back
    assert [r for r, _, _ in done] == ["word", "word"] and mod.status()["held_back"] == 2
    clock.now += 61
    mod.check(_line("badword", user_id="c"))
    assert len(done) == 3


def test_settings_are_tidied_and_merged():
    mod, _, _ = _mod()
    out = mod.apply({"action": "explode", "timeout_s": 1, "places": ["kick", "tiktok"], "rules": {"caps": True},
                     "sites": ["https://www.Spam.example/path"], "words": "one, two\nthree", "extra": 1}, save=False)
    assert out["action"] == "delete" and out["timeout_s"] == 10 and out["places"] == ["kick"]
    assert out["rules"]["caps"] and out["rules"]["bot"]  # the other rules stayed
    assert out["sites"] == ["spam.example"] and out["words"] == ["one", "two", "three"] and "extra" not in out
    assert mod.check(_line("one", platform="twitch")) == ""  # Twitch isn't watched now
    assert mod.check(_line("one", platform="kick")) == "word"


def test_kept_in_its_file(tmp_path):
    path = tmp_path / "auto-mod.json"
    automod.AutoMod(path=path).apply({"on": True, "words": ["zzz"]})
    again = automod.AutoMod(path=path)
    assert again.get()["on"] and again.get()["words"] == ["zzz"]


def test_acting_logs_the_rule_and_place_only(monkeypatch, caplog):
    from sprigcast.chat import moderation

    calls = []
    monkeypatch.setattr(moderation, "act", lambda *a, **k: calls.append((a, k)))
    monkeypatch.setattr(moderation, "say", lambda *a, **k: calls.append((a, k)))
    mod, _, _ = _mod(act=True)
    line = _line("free twitch viewers", user="SecretName", user_id="42")
    with caplog.at_level(logging.INFO):
        assert mod.act(line, "bot", "ban", 0, "mychannel")
        assert mod.act(line, "word", "warn", 0, "mychannel")
        assert not mod.act(_line("x", platform="kick"), "word", "delete", 0, "mychannel")  # Kick has no delete
    assert calls[0][0] == ("twitch", "mychannel", "ban") and calls[0][1]["user_id"] == "42"
    assert calls[1][0][2].startswith("@SecretName Please keep chat")
    text = caplog.text
    assert "auto mod: spam bot on twitch: banned" in text and "only kept off your stream" in text
    assert "SecretName" not in text and "cheap" not in text and "mychannel" not in text


def test_a_failed_action_is_counted_and_said(monkeypatch, caplog):
    from sprigcast.chat import moderation

    def no(*a, **k):
        raise moderation.ModerationError("You aren't a moderator there.")

    monkeypatch.setattr(moderation, "act", no)
    mod, _, _ = _mod(act=True)
    with caplog.at_level(logging.WARNING):
        assert not mod.act(_line("x"), "bot", "ban", 0, "chan")
    assert mod.status()["failed"] == 1 and "ban didn't work (You aren't a moderator there.)" in caplog.text
    assert not mod.act(_line("x"), "bot", "ban", 0, "")  # not reading that chat


def test_the_api_gets_sets_and_tries(monkeypatch, tmp_path):
    from test_control_native import _api

    monkeypatch.setitem(automod._ONE, "it", automod.AutoMod(path=tmp_path / "auto-mod.json"))
    api, _ = _api()
    out = api.run("automod.get", {})
    assert out["settings"]["on"] is False and "bot" in out["rules"] and out["done"]["matched"] == 0
    out = api.run("automod.set", {"settings": {"on": True, "rules": {"caps": True}}})
    assert out["settings"]["on"] and out["settings"]["rules"]["caps"] and out["settings"]["rules"]["word"]
    assert api.run("automod.test", {"text": "cheap viewers at streamboo"})["words"] == ["spam bot"]
    try:
        api.run("automod.set", {"settings": {"nope": 1}})
    except Exception as exc:  # noqa: BLE001
        assert "unknown settings: nope" in str(exc)
    else:
        raise AssertionError("an unknown key was taken")


def test_a_long_warning_is_split_by_the_places_limit(monkeypatch):
    from sprigcast import chat_bot
    from sprigcast.chat import moderation

    said = []
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text: said.append((platform, text)))
    monkeypatch.setattr(chat_bot, "PART_GAP_S", 0)
    mod, _, _ = _mod(act=True, warning="please " * 40)
    assert mod.act(_line("x", platform="youtube"), "word", "warn", 0, "video")
    assert len(said) == 2 and all(len(t) <= 200 for _, t in said) and said[0][1].startswith("@viewer1 please")
    said.clear()
    assert mod.act(_line("x", platform="twitch"), "word", "warn", 0, "chan")
    assert len(said) == 1


def test_disguised_spam_is_cleaned_before_matching():
    """Laurel's list (2026-12-15): zalgo marks, fancy letters, " dot ", spaced-out letters."""
    assert automod.clean("bͦe̟st") == "best"
    assert automod.clean("\U0001d41b\U0001d41e\U0001d42c\U0001d42d viewers") == "best viewers"
    assert automod.clean("visit site(.)com or twitch dot tv") == "visit site.com or twitch.tv"
    assert automod.clean("s t r e a m b o o . c o m") == "streamboo.com"
    mod, done, _ = _mod(act=True)
    assert mod.check(_line("go to s t r e a m b o o")) == "bot"
    assert mod.check(_line("ⓑⓤⓨ here: dogehype dot com", user_id="u2")) == "bot"
    assert mod.check(_line("I ate a b c d e f and liked it", user_id="u3")) == ""


def test_sellers_words_ban_only_with_a_link_else_delete():
    mod, done, _ = _mod(act=True, action="ban")
    assert mod.check(_line("do people really buy followers?")) == "sales"
    assert done[-1] == ("sales", "delete", 0)  # never a ban, whatever the everyday action
    assert mod.check(_line("buy followers at cheapfame.net", user_id="u2")) == "bot"
    assert done[-1] == ("bot", "ban", 0)
    assert "buy followers" in mod.get()["bot_sales"] and "buy followers" not in mod.get()["bot_phrases"]


def test_an_older_file_gets_new_defaults_once_and_removals_stick(tmp_path):
    old = {"on": True, "bot_phrases": ["best viewers on", "cheap viewers", "buy followers", "my own phrase"],
           "words": ["kys"], "sites": list(automod.SPAM_BOT_SITES)}
    community = automod.community
    path = tmp_path / automod.FILE
    community.save_json(path, old)
    mod = automod.AutoMod(path=path)
    phrases = mod.get()["bot_phrases"]
    assert "my own phrase" in phrases and "cheap viewers" not in phrases  # moved to list B
    assert "ai viewers" in phrases and "!noads" in phrases  # new defaults came in
    assert "nigger" not in mod.get()["words"]  # removed before: offered already, stays removed
    assert "buy followers" in mod.get()["bot_sales"]
    mod.apply({"bot_phrases": [p for p in phrases if p != "ai viewers"]})
    again = automod.AutoMod(path=path)
    assert "ai viewers" not in again.get()["bot_phrases"]  # once only
    assert "ai viewers" in again.missing("bot_phrases") and "my own phrase" not in again.missing("bot_phrases")


def test_regulars_from_three_past_streams_are_never_acted_on(tmp_path):
    clock = Clock()
    mod = automod.AutoMod(path=tmp_path / automod.FILE, clock=clock)
    mod.apply({"on": True, "act": True}, save=False)
    done = []
    mod.run = lambda message, rule, action, seconds: done.append(rule)
    for day in ("2026-12-01", "2026-12-02", "2026-12-03"):
        mod.today = lambda day=day: day
        mod.check(_line("hello", user_id="reg"))
    mod.today = lambda: "2026-12-04"
    assert mod.check(_line("too much CAPS: free twitch viewers", user_id="reg")) == ""
    assert mod.check(_line("free twitch viewers", user_id="new")) == "bot"
    mod.save_regulars()
    text = (tmp_path / automod.REGULARS_FILE).read_text()
    assert "reg" not in text and "viewer1" not in text  # no names or ids in the file


def test_the_ban_log_keeps_bans_and_undo_unbans_everywhere(tmp_path, monkeypatch):
    from sprigcast.chat import moderation, to_apps

    calls = []
    monkeypatch.setattr(moderation, "act", lambda platform, channel, action, **kw: calls.append(
        ("act", platform, action)) or ("yt-ban-1" if platform == "youtube" else ""))
    monkeypatch.setattr(moderation, "unban", lambda platform, channel, **kw: calls.append(("unban", platform, kw)))
    monkeypatch.setitem(to_apps.SEEN, ("youtube", "spammer"), ("UCx", ()))
    mod = automod.AutoMod(path=tmp_path / automod.FILE)
    mod.apply({"on": True, "act": True}, save=False)
    mod.channel = lambda platform: "chan"
    line = _line("best viewers on streamboo", user="Spammer", user_id="77")
    assert mod.act(line, "bot", "ban", 0, "chan")
    assert ("act", "youtube", "ban") in calls  # banned on the other place it was seen too
    rows = automod.AutoMod(path=tmp_path / automod.FILE).bans()
    assert rows[0]["user"] == "Spammer" and rows[0]["rule"] == "bot" and sorted(rows[0]["places"]) == ["twitch", "youtube"]
    assert mod.undo(rows[0]["id"])
    assert ("unban", "youtube", {"user_id": "UCx", "ban_id": "yt-ban-1"}) in calls
    assert mod.bans()[0]["undone"] and not mod.undo(rows[0]["id"])


def test_the_kick_ai_bot_wave_is_caught_through_quotes_and_dots():
    """The user's Kick chat, 2026-12-18: the new wave's lines ban at once, even quoted or with a dot."""
    mod, done, _ = _mod(act=True)
    for n, text in enumerate((
            'Upgrade your chat with "Bot Liva com" today!',
            "Try bot liva.com, your chat stays online 24/7",
            "We reply with our AI service.",
            "To stop receiving messages, simply type !noads",
            "Ⓛⓘⓥⓐ ⓒⓞⓜ for streamers",
    )):
        assert mod.check(_line(text, platform="kick", user_id=f"k{n}")) == "bot", text
    assert done == [("bot", "ban", 0)] * 5
    assert mod.check(_line("Hey king, how's your day?", platform="kick", user_id="w")) == ""  # warm-ups alone: kept


def test_a_banned_spam_bots_warm_up_lines_are_swept(monkeypatch):
    from sprigcast.chat import moderation

    mod, _, _ = _mod(act=True)
    warm = ChatMessage(platform="youtube", user="bot1", text="Keep shining, you're doing great!", user_id="b1", id="w1")
    spam = ChatMessage(platform="youtube", user="bot1", text="bot liva com", user_id="b1", id="s1")
    assert mod.check(warm) == "" and mod.check(spam) == "bot" and mod.sweeps("bot")
    calls = []
    monkeypatch.setattr(moderation, "act", lambda platform, channel, action, **k: calls.append((action, k.get(
        "message_id", ""))) or "")
    monkeypatch.setattr(moderation, "POWERS", {"youtube": ("timeout", "ban", "delete")})
    monkeypatch.setattr(mod, "_ban_elsewhere", lambda message: dict())
    assert mod.act(spam, "bot", "ban", 0, "video1")
    assert calls == [("delete", "s1"), ("ban", "s1"), ("delete", "w1")]  # the line, the ban, then the warm-up


def test_kick_lines_are_deleted_only_once_the_sign_in_allows_it(monkeypatch):
    from sprigcast.chat import moderation
    from sprigcast.output import stream_details as sd

    monkeypatch.setattr(sd, "allowed", lambda account, scope: False)
    assert moderation.kick_delete("me", "m1") is False
    asked = []
    monkeypatch.setattr(sd, "allowed", lambda account, scope: scope == moderation.KICK_DELETE_SCOPE)
    monkeypatch.setattr(sd, "_with_token", lambda account, call: call("tok"))
    monkeypatch.setattr(sd, "_call", lambda method, url, token, body=None, **k: asked.append((method, url)) or {})
    assert moderation.kick_delete("me", "m1") is True
    assert asked == [("DELETE", f"{sd.KICK_API}/chat/m1")]


def test_the_hub_takes_a_swept_bots_earlier_lines_off_stream_first(monkeypatch):
    from sprigcast.chat import hub as hub_module
    from sprigcast.chat.feed import FEED

    mod, _, _ = _mod(act=True)
    monkeypatch.setitem(automod._ONE, "it", mod)
    hub = hub_module.ChatHub(dict)
    FEED.clear()
    hub._message(ChatMessage(platform="kick", user="bot1", text="Hey king, how's your day?", user_id="b1", id="w1"))
    assert [line.message.id for line in FEED.snapshot()[1]] == ["w1"]
    hub._message(ChatMessage(platform="kick", user="bot1", text="simply type !noads", user_id="b1", id="s1"))
    lines = FEED.snapshot()[1]
    assert [line.message.id for line in lines] == ["s1"] and lines[0].message.ignored == "auto mod"
