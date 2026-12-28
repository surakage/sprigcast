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
    mod.apply({"on": True, "ladder": False, **settings}, save=False)  # (the ladder has its own tests below)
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


def test_the_ladder_warns_first_then_times_out_longer_then_bans():
    mod, done, clock = _mod(act=True, ladder=True, action="ban", words=["badword"], cooldown_s=10)
    for _ in range(5):
        mod.check(_line("badword"))
        clock.now += 11
    assert done == [("word", "warn", 0), ("word", "timeout", 60), ("word", "timeout", 600), ("word", "ban", 0),
                    ("word", "ban", 0)]  # past the last step it stays there
    clock.now += 61  # (past the actions-a-minute limit)
    mod.check(_line("badword", user_id="someone-else"))
    assert done[-1] == ("word", "warn", 0)  # everyone climbs their own


def test_the_ladder_starts_over_after_a_day_and_a_held_back_match_climbs_nothing():
    mod, done, clock = _mod(act=True, ladder=True, words=["badword"], cooldown_s=60)
    mod.check(_line("badword"))
    mod.check(_line("badword"))  # at once: held back by the one-a-chatter limit
    assert done == [("word", "warn", 0)] and mod.ladder_step("twitch", "u1") == 1
    clock.now += 86400 + 1
    assert mod.ladder_step("twitch", "u1") == 0
    mod.check(_line("badword"))
    assert done[-1] == ("word", "warn", 0)


def test_the_ladder_never_slows_a_spam_bots_ban_and_sellers_words_stay_a_delete():
    mod, done, _ = _mod(act=True, ladder=True)
    mod.check(_line("Best viewers on streamboo .com", user_id="bot"))
    mod.check(_line("do people really buy followers", user_id="asker"))
    assert done == [("bot", "ban", 0), ("sales", "delete", 0)] and mod.ladder_step("twitch", "asker") == 0


def test_the_ladders_steps_are_yours_and_an_old_file_keeps_its_choice():
    mod, _, _ = _mod(act=True, ladder=True, words=["badword"], cooldown_s=10,
                     ladder_steps=[{"action": "delete"}, {"action": "timeout", "seconds": 5},
                                   {"action": "explode"}])
    assert mod.get()["ladder_steps"] == [{"action": "delete", "seconds": 0}, {"action": "timeout", "seconds": 10}]
    assert mod.apply({"ladder_steps": []}, save=False)["ladder_steps"] == [dict(s) for s in automod.LADDER]
    assert automod.with_new_defaults({"on": True, "offender_timeout": False})["ladder"] is False
    assert automod.tidy(automod.with_new_defaults({"on": True, "offender_timeout": True}))["ladder"] is True


def test_a_ladder_step_takes_the_line_off_chat_and_is_logged(monkeypatch):
    from sprigcast.chat import moderation

    calls, logged = [], []
    monkeypatch.setattr(moderation, "act", lambda platform, channel, action, **k: calls.append((platform, action)))
    monkeypatch.setattr(moderation, "say", lambda platform, channel, text, **k: calls.append((platform, "say", text)))
    monkeypatch.setattr(moderation, "warn", lambda platform, channel, **k: platform == "twitch")
    mod, _, _ = _mod(act=True, ladder=True)
    mod.logged = lambda action, place, **more: logged.append((action, place, more["by"], more["user"], more["why"]))
    assert mod.act(_line("badword"), "word", "warn", 0, "mychannel")
    assert calls == [("twitch", "delete")]  # Twitch's own warning was given, so nothing is said in chat
    calls.clear()
    assert mod.act(_line("badword", platform="youtube"), "word", "warn", 0, "video1")
    assert calls == [("youtube", "delete"), ("youtube", "say", "@viewer1 " + mod.settings["warning"])]
    assert logged == [("warn", "twitch", "sprigcast", "viewer1", "blocked word"),
                      ("warn", "youtube", "sprigcast", "viewer1", "blocked word")]
    assert mod.status()["warn"] == 2


def test_light_balanced_and_strict_set_every_rule_and_any_change_makes_it_custom():
    mod, _, _ = _mod()
    assert mod.get()["level"] == "light"  # how Auto Mod comes
    out = mod.apply({"level": "strict"}, save=False)
    assert out["level"] == "strict" and out["max_links"] == 1
    assert all(on for rule, on in out["rules"].items() if rule != "language")  # (Language is never a level's)
    out = mod.apply({"level": "balanced"}, save=False)
    assert out["level"] == "balanced" and out["rules"]["emotes"] and not out["rules"]["long"] and out["max_links"] == 2
    out = mod.apply({"level": "balanced", "rules": {"caps": False}}, save=False)  # the page sends the level back too
    assert out["level"] == "custom" and not out["rules"]["caps"] and out["rules"]["links"]
    assert mod.apply({"rules": {"caps": True}}, save=False)["level"] == "balanced"  # put back by hand: it matches again
    assert mod.apply({"max_emotes": 30}, save=False)["level"] == "custom"
    assert mod.apply({"level": "light", "words": ["mine"]}, save=False)["words"] == ["mine"]  # lists are never a level's
    assert mod.apply({"level": "nonsense"}, save=False)["level"] == "light"


def test_too_many_emotes_counts_each_places_emotes_the_extra_ones_and_emoji():
    mod, _, _ = _mod(rules={"emotes": True}, max_emotes=3)
    assert mod.rules_for("Kappa Kappa Kappa", emotes=[(0, 4, "25"), (6, 10, "25"), (12, 16, "25")]) == []
    assert mod.rules_for("Kappa Kappa Kappa 😂", emotes=[(0, 4, "25"), (6, 10, "25"), (12, 16, "25")]) == ["emotes"]
    assert mod.rules_for("😂😂😂😂") == ["emotes"] and mod.rules_for("so funny 😂😂😂") == []
    assert mod.rules_for("👨‍👩‍👧 hi") == []  # one family, held together by joiners, is three emoji and no symbols
    line = _line("catJAM catJAM catJAM catJAM")
    line.emotes = [(0, 5, "7tv-1"), (7, 12, "7tv-1"), (14, 19, "7tv-1"), (21, 26, "7tv-1")]
    assert mod.check(line) == "emotes"


def test_too_many_symbols_leaves_normal_lines_emotes_and_other_alphabets_alone():
    mod, _, _ = _mod(rules={"symbols": True, "emotes": False})
    assert mod.rules_for("▓▓▓▒▒▒░░░ ★彡 ░░░▒▒▒▓▓▓") == ["symbols"]
    assert mod.rules_for("$$$ !!! ### @@@") == ["symbols"]
    assert mod.rules_for("wait, what?! no way... really?!") == []  # everyday punctuation is a small part of it
    assert mod.rules_for("?!?!") == []  # too few to count
    assert mod.rules_for("これは日本語のメッセージです、よろしく！") == []
    assert mod.rules_for("😂😂😂😂😂😂😂😂😂😂") == []  # emoji are emotes, not symbols
    assert automod.emotes_and_symbols("Kappa !!", [(0, 4, "25")]) == (1, 2, 2)


def test_a_permit_lets_one_chatter_past_every_rule_for_a_while():
    mod, _, clock = _mod(act=True, rules={"links": True, "first_link": True}, max_links=0, sites=["bad.example"])
    assert mod.check(_line("see https://clips.example/1", user="Fern")) != ""
    assert mod.permit("@Fern") == 60 and mod.permitted("fern")
    assert mod.check(_line("see https://bad.example/1", user="Fern")) == ""
    assert mod.check(_line("see https://bad.example/1", user="Moss", user_id="u2")) == "site"  # only who was named
    clock.now += 61
    assert not mod.permitted("fern") and mod.check(_line("see https://bad.example/1", user="Fern")) == "site"
    assert mod.permit("") == 0


def test_a_nuke_finds_the_word_in_recent_lines_and_times_out_who_typed_it(monkeypatch):
    from sprigcast.chat import moderation

    calls, logged = [], []
    monkeypatch.setattr(moderation, "act", lambda platform, channel, action, **k: calls.append(
        (platform, action, k.get("user_id"), k.get("seconds"))))
    mod, _, clock = _mod(on=False)  # !nuke works with Auto Mod's own checks off too
    mod.channel = lambda platform: "mychannel"
    mod.logged = lambda action, place, **more: logged.append((action, place, more["by"], more["mod"], more["user"]))

    def said(text, user, user_id, badges=()):
        mod.check(ChatMessage(platform="twitch", user=user, text=text, user_id=user_id, id=f"m{len(mod._lines)}",
                              badges=badges))

    said("old line with Raffle", "Early", "u0")
    clock.now += automod.NUKE_LOOK_S + 1
    said("free raffle here", "Ann", "u1")
    said("RAFFLE raffle", "Ann", "u1")
    said("the raffles are fun", "Ben", "u2")  # whole words only
    said("raffle", "Mod", "u3", badges=("moderator",))
    said("join the raffle", "Cat", "u4")
    assert [m.user for m in mod.nuke_find("raffle")] == ["Ann", "Ann", "Cat"]
    assert mod.nuke_find("") == [] and mod.nuke_find("nothing") == []
    assert mod.nuke("Raffle", mod="Mod") == (2, 3)
    assert calls == [("twitch", "timeout", "u1", 60), ("twitch", "timeout", "u4", 60)]
    assert logged == [("timeout", "twitch", "mod", "Mod", "Ann"), ("timeout", "twitch", "mod", "Mod", "Cat")]


def test_the_logbook_has_no_names_or_words_for_the_new_parts(caplog, monkeypatch):
    from sprigcast.chat import moderation

    monkeypatch.setattr(moderation, "act", lambda *a, **k: "")
    monkeypatch.setattr(moderation, "say", lambda *a, **k: None)
    mod, _, _ = _mod(act=True, ladder=True, words=["secretword"])
    mod.channel = lambda platform: "mychannel"
    with caplog.at_level(logging.INFO):
        mod.check(ChatMessage(platform="twitch", user="NamedViewer", text="a secretword", user_id="u1", id="m1"))
        mod.act(_line("a secretword", user="NamedViewer"), "word", "warn", 0, "mychannel")
        mod.nuke("secretword", mod="NamedMod")
    assert "NamedViewer" not in caplog.text and "secretword" not in caplog.text and "NamedMod" not in caplog.text


def test_at_most_so_many_actions_a_minute_and_one_a_chatter():
    mod, done, clock = _mod(act=True, words=["badword"], per_minute=2)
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


def test_the_language_rule_catches_lines_mostly_in_an_alphabet_you_didnt_pick():
    mod, _, _ = _mod(rules={"language": True})
    assert mod.rules_for("Привет всем, как дела сегодня") == ["language"]
    assert mod.rules_for("hello everyone, how are you today") == []
    assert mod.rules_for("thanks! спасибо") == []  # mostly yours
    assert mod.rules_for("да") == []  # too short to count
    assert mod.rules_for("café señor über naïve") == []  # accents are still Latin
    assert mod.rules_for("😂😂😂 !!! 12345") == []  # no letters at all
    assert mod.apply({"languages": ["latin", "cyrillic", "klingon"]}, save=False)["languages"] == ["latin", "cyrillic"]
    assert mod.rules_for("Привет всем, как дела сегодня") == [] and mod.rules_for("こんにちは、みなさん元気ですか") == ["language"]
    assert mod.apply({"languages": []}, save=False)["languages"] == ["latin"]


def test_no_level_turns_the_language_rule_on_or_off():
    mod, _, _ = _mod(rules={"language": True})
    assert mod.get()["level"] == "light"
    out = mod.apply({"level": "strict"}, save=False)
    assert out["level"] == "strict" and out["rules"]["language"] is True
    out = mod.apply({"rules": {"language": False}}, save=False)
    assert out["level"] == "strict" and out["rules"]["language"] is False


def test_a_filter_can_have_its_own_action_and_warning_and_then_skips_the_ladder():
    mod, done, clock = _mod(act=True, ladder=True, cooldown_s=0, rules={"caps": True, "links": True},
                            rule_actions={"caps": {"action": "timeout", "seconds": 30}, "links": "observe",
                                          "bot": "warn", "nothing": "ban", "letters": {"action": "nope"}},
                            rule_warnings={"caps": "  Easy on   the caps.  ", "links": "", "bot": "x"})
    s = mod.get()
    assert s["rule_actions"] == {"caps": {"action": "timeout", "seconds": 30}, "links": {"action": "observe", "seconds": 0}}
    assert s["rule_warnings"] == {"caps": "Easy on the caps."} and s["level"] == "custom"
    for _ in range(3):  # its own action every time: no step up the ladder
        clock.now += 61
        assert mod.check(_line("THIS IS ALL IN CAPITAL LETTERS OK")) == "caps"
    assert done == [("caps", "timeout", 30)] * 3 and mod.ladder_step("twitch", "u1") == 0
    line = _line("one.example.com two.example.com three.example.com four.example.com")
    assert mod.check(line) == "links" and line.ignored == "auto mod" and len(done) == 3  # Hide on Stream only
    assert mod.rule_action("caps") == {"action": "timeout", "seconds": 30, "own": True, "ladder": False}
    assert mod.rule_action("word") == {"action": "warn", "seconds": 0, "own": False, "ladder": True}
    assert mod.rule_action("bot")["action"] == "ban" and mod.rule_action("sales")["action"] == "delete"
    mod.apply({"rule_actions": {"caps": {"action": "default"}}}, save=False)  # back to the ladder; links stays
    assert set(mod.get()["rule_actions"]) == {"links"} and mod.rule_action("caps")["ladder"]
    mod.apply({"level": "balanced"}, save=False)  # a level starts every filter's action over
    assert mod.get()["rule_actions"] == {} and mod.get()["level"] == "balanced"
    mod.apply({"ladder": False, "action": "delete"}, save=False)
    assert mod.rule_action("word") == {"action": "delete", "seconds": 0, "own": False, "ladder": False}


def test_a_filters_own_warning_is_what_the_chatter_is_told(monkeypatch):
    mod, _, _ = _mod(act=True, rule_actions={"caps": "warn"}, rule_warnings={"caps": "Easy on the caps."})
    told, gone = [], []
    monkeypatch.setattr(mod, "warn", lambda platform, channel, user, user_id, reason: told.append(reason) or True)
    monkeypatch.setattr(mod, "_delete", lambda *a, **k: gone.append(a) or True)
    assert mod.act(_line("SHOUTING A LOT IN CHAT"), "caps", "warn", 0, "channel")
    assert mod.act(_line("a blocked word"), "word", "warn", 0, "channel")
    assert told == ["Easy on the caps.", mod.get()["warning"]] and len(gone) == 1  # (its own action takes the line)


def test_a_link_on_the_scam_list_is_a_scam_link_and_the_list_is_only_asked_for_while_the_rule_is_on(monkeypatch):
    from sprigcast.chat import scam_sites

    asked = []
    monkeypatch.setattr(scam_sites, "has", lambda host: host == "free-drops.example")
    monkeypatch.setattr(scam_sites, "refresh_if_due", lambda: asked.append(1))
    mod, done, clock = _mod(act=True, rules={"scam": True})
    assert mod.check(_line("claim it at https://free-drops.example/login now")) == "scam"
    assert mod.check(_line("my clip https://clips.example/abc")) == "" and automod.RULE_WORDS["scam"] == "scam link"
    mod.scam_tick()
    mod.scam_tick()  # at most once a minute
    clock.now += 61
    mod.scam_tick()
    assert len(asked) == 2
    mod.apply({"rules": {"scam": False}}, save=False)
    clock.now += 61
    mod.scam_tick()
    assert len(asked) == 2 and mod.check(_line("https://free-drops.example")) == ""  # off: no download, no match
    assert automod.LEVEL_SETTINGS["balanced"]["rules"]["scam"] and not automod.LEVEL_SETTINGS["light"]["rules"]["scam"]
