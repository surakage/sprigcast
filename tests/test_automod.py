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
    line = _line("cheap viewers here")
    assert mod.check(line) == "bot" and line.ignored == "auto mod"
    assert done == [] and mod.status()["matched"] == 1 and mod.status()["rules"] == {"bot": 1}


def test_off_checks_nothing():
    mod, done, _ = _mod(on=False, act=True)
    line = _line("cheap viewers here")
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
    nightbot = _line("cheap viewers", user="Nightbot")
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
    line = _line("cheap viewers", user="SecretName", user_id="42")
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
