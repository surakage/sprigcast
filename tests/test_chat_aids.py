"""Stream Helpers (chat_aids.py): raid help, raid shoutouts, ad notices, the go-live check, moderators' timers,
the group shoutout and facts. Nothing here asks Twitch: the hooks are swapped."""

from types import SimpleNamespace

import pytest

from sprigcast import chat_aids, chat_facts


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def aid():
    clock = Clock()
    helper = chat_aids.Helpers(path=None, clock=clock, mono=clock)
    helper.clock = clock
    helper.said = []
    helper.asked = []
    helper.ads = {"next_ad_at": 0, "duration": 60, "snooze_count": 2}
    helper.run = lambda job, *args: job(*args)
    helper.say = lambda text, place: helper.said.append((place, text))
    helper.live = lambda: True

    def snooze():
        helper.asked.append("snooze")
        return {"next_ad_at": helper.ads["next_ad_at"] + 300, "snooze_count": 1}

    helper.twitch = SimpleNamespace(
        ads=lambda: helper.ads, snooze=snooze, shoutout=lambda name: helper.asked.append(("shoutout", name)),
        modes=lambda: helper.modes, signed_in=lambda: True,
        set_modes=lambda changes: helper.asked.append(("modes", changes)))
    helper.modes = {"slow": 0, "followersOnly": -1, "subsOnly": False, "emoteOnly": False}
    helper.sprout_shouts = lambda place, amount: False
    return helper


def raid(name="Fern", amount=24, place="twitch"):
    return SimpleNamespace(kind="raid", user=name, amount=amount, platform=place)


def test_everything_is_off_at_first(aid):
    assert not any(aid.get()[key] for key in chat_aids.SWITCHES)
    assert not aid.wants_events()
    for word in chat_aids.WORDS:
        assert aid.command(word, ["10m", "tea"], True, "twitch") is None
    aid.event(raid())
    aid.raided_out("Moss", "moss")
    aid.tick()
    assert aid.said == [] and aid.asked == []


def test_a_raid_snoozes_an_ad_that_is_close(aid):
    aid.apply(raid_snooze=True)
    aid.ads["next_ad_at"] = aid.clock.now + 200
    aid.event(raid())
    assert aid.asked == ["snooze"] and aid.snoozes == 1 and aid.next_ad == aid.clock.now + 500


def test_a_far_ad_or_no_snoozes_left_is_left_alone(aid):
    aid.apply(raid_snooze=True)
    aid.ads["next_ad_at"] = aid.clock.now + 900
    aid.event(raid())
    aid.ads.update(next_ad_at=aid.clock.now + 100, snooze_count=0)
    aid.event(raid("Moss"))
    aid.event(raid("Kick Friend", place="kick"))  # only Twitch has ad breaks to snooze
    assert aid.asked == []


def test_raiding_out_says_who_and_the_link(aid):
    aid.apply(raid_out=True)
    aid.raided_out("MossyOak", "mossyoak")
    assert aid.said == [("twitch", "We're raiding MossyOak! Come along: https://twitch.tv/mossyoak")]


def test_raiders_are_thanked_once_and_by_the_mods_command(aid):
    aid.apply(raid_thanks=True)
    assert aid.command("raiders", [], True, "twitch") == "No raids yet this stream."
    aid.event(raid("Fern", 24))
    aid.event(raid("Fern", 24))  # the same raid told twice counts once
    aid.event(raid("Moss", 1500))
    assert aid.command("raiders", [], False, "twitch") is None  # moderators only
    assert aid.command("raiders", [], True, "twitch") == "Thank you for the raids today: Fern (24), Moss (1,500) 💚"
    aid.ending({"step": "start"})
    aid.raided_out("Oak", "oak")  # already thanked as the ending started
    assert aid.said == [("twitch", "Thank you for the raids today: Fern (24), Moss (1,500) 💚")]
    aid.went_live()
    assert aid.raiders == []


def test_a_raid_shoutout_waits_then_says_the_line_and_shouts_on_twitch(aid):
    aid.apply(raid_shoutout=True, raid_shoutout_least=10, raid_shoutout_wait_s=20)
    aid.event(raid("Tiny", 3))
    aid.event(raid("Fern", 24))
    aid.tick()
    assert aid.said == []
    aid.clock.now += 21
    aid.tick()
    line = "Thank you for the raid, Fern! Everyone go give them a follow: https://twitch.tv/fern"
    assert aid.said == [("twitch", line)]
    assert aid.asked == [("shoutout", "Fern")]
    aid.event(raid("Kicker", 50, "kick"))
    aid.clock.now += 21
    aid.tick()
    assert aid.said[-1][0] == "kick" and "https://kick.com/kicker" in aid.said[-1][1]
    assert aid.asked == [("shoutout", "Fern")]  # only Twitch has a shoutout of its own


def test_a_sprout_that_shouts_the_raid_out_wins(aid):
    aid.apply(raid_shoutout=True, raid_shoutout_least=1, raid_shoutout_wait_s=0)
    aid.sprout_shouts = lambda place, amount: True
    aid.event(raid())
    aid.tick()
    assert aid.said == [] and aid.asked == []


def test_sprouts_are_asked_about_a_raid_this_size(monkeypatch):
    from sprigcast import sprouts

    rows = [{"on": True, "when": [{"kind": "raid", "places": ["twitch"], "least": 10}], "do": [{"kind": "shoutout"}]},
            {"on": False, "when": [{"kind": "raid", "places": ["kick"], "least": 0}], "do": [{"kind": "shoutout"}]}]
    monkeypatch.setattr(sprouts, "all_sprouts", lambda: rows)
    assert chat_aids._sprout_shouts("twitch", 24)
    assert not chat_aids._sprout_shouts("twitch", 5)
    assert not chat_aids._sprout_shouts("kick", 24)  # that Sprout is off
    assert chat_aids.sprout_shouts_raiders() and chat_aids.sprout_shouts_raiders("twitch")
    assert not chat_aids.sprout_shouts_raiders("kick")
    rows[0]["do"] = [{"kind": "say"}]
    assert not chat_aids.sprout_shouts_raiders()


def test_ad_notices_before_at_the_start_and_at_the_end(aid):
    aid.apply(ad_notices=True)
    aid.ads["next_ad_at"] = aid.clock.now + 200
    aid.tick()  # reads the schedule
    assert aid.said == []
    aid.clock.now += 145
    aid.tick()
    aid.tick()
    assert aid.said == [("twitch", "Heads up: an ad break starts in about a minute.")]
    aid.clock.now += 55
    aid.event(SimpleNamespace(kind="ad", amount=90, platform="twitch"))
    assert aid.said[-1] == ("twitch", "An ad break is running (1m 30s). Thanks for sticking around!")
    aid.clock.now += 89
    aid.tick()
    assert len(aid.said) == 2
    aid.clock.now += 2
    aid.tick()
    assert aid.said[-1] == ("twitch", "The ads are over. Welcome back!") and len(aid.said) == 3


def test_an_empty_line_is_not_said(aid):
    aid.apply(ad_notices=True, ad_start_text="")
    aid.event(SimpleNamespace(kind="ad", amount=30, platform="twitch"))
    assert aid.said == []
    assert aid.apply(ad_start_text=None)["ad_start_text"] == chat_aids.TEXTS["ad_start_text"]


def test_nextad_for_everyone_on_twitch(aid):
    aid.apply(next_ad=True)
    assert aid.command("nextad", [], False, "twitch") == "No ad break is scheduled right now."
    aid.ads["next_ad_at"] = aid.clock.now + 12 * 60
    aid.tick()
    assert aid.command("nextad", [], False, "twitch") == "The next ad break is in about 12 minutes."
    assert aid.command("nextad", [], False, "kick") is None  # only Twitch tells an app its ad breaks
    aid.event(SimpleNamespace(kind="ad", amount=60, platform="twitch"))
    assert aid.command("nextad", [], False, "twitch") == "An ad break is running: back in 1m."
    assert aid.said == []  # notices are their own switch


def test_the_go_live_check_tells_you_not_chat(aid):
    told = []
    aid.on_note(told.append)
    aid.apply(live_check=True)
    aid.went_live()
    assert told == [] and aid.note() == ""
    aid.modes.update(slow=30, followersOnly=0, emoteOnly=True)
    aid.went_live()
    assert aid.note() == "Twitch chat is still in Slow Mode, Followers-Only Chat and Emote-Only Chat."
    assert told == [aid.note()] and aid.said == []
    assert [row["key"] for row in aid.modes_on()] == ["slow", "followersOnly", "emoteOnly"]
    aid.turn_off("followersOnly")
    assert aid.asked == [("modes", {"followersOnly": -1})]
    aid.leave_on("slow")
    assert aid.note() == "Twitch chat is still in Emote-Only Chat." and aid.status()["modes"] == [
        {"key": "emoteOnly", "name": "Emote-Only Chat"}]
    aid.clear_note()
    assert told[-1] == "" and aid.status()["note"] == "" and aid.modes_on() == []


def test_how_close_an_ad_must_be_is_yours_to_set(aid):
    aid.apply(raid_snooze=True, raid_snooze_within_s=120)
    aid.ads["next_ad_at"] = aid.clock.now + 200
    aid.event(raid())
    assert aid.asked == []
    aid.ads["next_ad_at"] = aid.clock.now + 100
    aid.event(raid("Moss"))
    assert aid.asked == ["snooze"]


def test_a_moderators_timer(aid):
    aid.apply(timers=True)
    assert aid.command("timer", ["10m", "snack", "break"], False, "twitch") is None
    assert aid.command("timer", ["10m", "snack", "break"], True, "twitch") == "Timer snack break set: 10m."
    assert aid.command("timer", ["90s"], True, "kick") == "Timer Timer set: 1m 30s."
    assert aid.command("timers", [], True, "twitch") == "Timers: Timer (1m 30s), snack break (10m)"
    assert aid.command("timer", ["soon"], True, "twitch").startswith("Like this")
    assert aid.command("timer", ["cancel", "Snack Break"], True, "twitch") == "Timer snack break canceled."
    assert aid.command("timer", ["cancel", "tea"], True, "twitch") == "No timer by that name. !timer lists them."
    aid.clock.now += 91
    aid.tick()
    assert aid.said == [("kick", "⏰ Timer: time's up!")]
    assert aid.command("timer", [], True, "twitch").startswith("No timers running")


def test_at_most_ten_timers_and_the_same_name_starts_over(aid):
    aid.apply(timers=True)
    for n in range(chat_aids.TIMERS_MOST):
        aid.command("timer", ["5m", f"t{n}"], True, "twitch")
    assert "running already" in aid.command("timer", ["5m", "one more"], True, "twitch")
    assert aid.command("timer", ["1h", "T3"], True, "twitch") == "Timer T3 set: 1h."
    assert len(aid.timers) == chat_aids.TIMERS_MOST


@pytest.mark.parametrize(("word", "seconds"), [("10m", 600), ("90s", 90), ("1h30m", 5400), ("2:30", 150), ("15", 900),
                                               ("", 0), ("soon", 0), ("m", 0), ("99999", 0)])
def test_timer_lengths(word, seconds):
    assert chat_aids.seconds_of(word) == seconds


def test_a_group_shoutout_in_one_line(aid):
    aid.apply(group_shoutout=True)
    assert aid.command("soall", ["@Fern", "moss,", "FERN", "no way!"], True, "twitch") == (
        "Go give these streamers a follow: twitch.tv/fern, twitch.tv/moss")
    many = [f"name{n}" for n in range(14)]
    assert aid.command("soall", many, True, "kick").count("kick.com/") == chat_aids.GROUP_MOST
    assert aid.command("soall", [], True, "twitch").startswith("Name up to 10")
    assert aid.command("soall", ["fern"], False, "twitch") is None


def test_facts_come_from_our_own_list_and_do_not_repeat(aid):
    aid.apply(facts=True)
    assert aid.command("slothfact", [], False, "twitch") in chat_facts.SLOTH
    assert aid.command("critterfact", [], False, "kick") in chat_facts.CRITTER
    seen = {aid.command("fact", [], False, "youtube") for _ in range(len(chat_facts.SLOTH + chat_facts.CRITTER) - 1)}
    assert len(seen) >= len(chat_facts.SLOTH + chat_facts.CRITTER) - 2
    assert chat_facts.fill("Did you know? {fact:sloth}")[len("Did you know? "):] in chat_facts.SLOTH
    assert chat_facts.fill("{facts} stays") == "{facts} stays"
    for line in chat_facts.SLOTH + chat_facts.CRITTER:
        assert 20 <= len(line) <= 140 and line.endswith(".")


def test_settings_are_tidied_and_kept(tmp_path):
    path = tmp_path / "helpers.json"
    helper = chat_aids.Helpers(path=path)
    out = helper.apply(raid_shoutout=1, raid_shoutout_least="x", raid_shoutout_wait_s=9999, extra=5,
                       group_text="  Go   see {links}  ")
    assert out["raid_shoutout"] is True and out["raid_shoutout_least"] == 5 and out["raid_shoutout_wait_s"] == 300
    assert "extra" not in out and out["group_text"] == "Go see {links}"
    assert chat_aids.Helpers(path=path).get() == out
    assert helper.wants_events()


# In chat, through the Chat Bot ---------------------------------------------------------------------------------

@pytest.fixture
def sent(monkeypatch):
    from sprigcast import chat_bot

    lines = []
    monkeypatch.setattr(chat_bot, "say", lambda text, places=("twitch",), as_bot=True, what="": lines.append(text))
    helper = chat_aids.Helpers(path=None)
    helper.live = lambda: True
    helper.twitch = SimpleNamespace(ads=dict, snooze=dict, shoutout=lambda name: None, modes=dict,
                                    signed_in=lambda: False)
    monkeypatch.setitem(chat_aids._ONE, "it", helper)
    chat_bot.RUN.reset()
    chat_bot.save(chat_bot.defaults(), taken={})
    return lines


def msg(text, user="Fern", badges=(), platform="twitch"):
    from sprigcast.chat import ChatMessage

    return ChatMessage(platform=platform, user=user, text=text, badges=tuple(badges), user_id=user.lower())


def test_the_words_work_in_chat_once_turned_on(sent):
    from sprigcast import chat_bot

    assert chat_bot.heard(msg("!fact")) == ""  # off: not a command
    chat_aids.one().apply(facts=True, timers=True, group_shoutout=True)
    assert chat_bot.heard(msg("!slothfact")) in chat_facts.SLOTH
    assert chat_bot.heard(msg("!timer 10m tea")) == ""  # a viewer can't
    assert chat_bot.heard(msg("!timer 10m tea", "Mod", ("moderator",))) == "Timer tea set: 10m."
    assert chat_bot.heard(msg("!soall fern moss", "Mod", ("moderator",), "kick")) == (
        "Go give these streamers a follow: kick.com/fern, kick.com/moss")
    assert sent[-1].startswith("Go give these streamers")


def test_a_command_of_yours_with_the_same_name_wins(sent):
    from sprigcast import chat_bot

    chat_aids.one().apply(facts=True)
    data = chat_bot.load()
    data["commands"].append({**chat_bot.preset("so"), "name": "fact", "reply": "Mine.", "action": "", "who": "everyone"})
    chat_bot.save(data, taken={})
    assert chat_bot.heard(msg("!fact")) == "Mine."


def test_the_fact_fill_in(sent):
    from sprigcast import chat_bot

    assert chat_bot.fill_words("Sloth fact: {fact:sloth}", "twitch")[len("Sloth fact: "):] in chat_facts.SLOTH


def test_your_own_raid_is_asked_for_and_told(monkeypatch):
    from sprigcast.chat import twitch_events as te

    bodies, _missing = te.subscriptions("42", set())
    assert {"type": "channel.raid", "version": "1", "condition": {"from_broadcaster_user_id": "42"}} in bodies
    assert {"type": "channel.raid", "version": "1", "condition": {"to_broadcaster_user_id": "42"}} in bodies
    helper = chat_aids.Helpers(path=None)
    said = []
    helper.say = lambda text, place: said.append((place, text))
    helper.apply(raid_out=True)
    monkeypatch.setitem(chat_aids._ONE, "it", helper)
    te._raided_out({"to_broadcaster_user_name": "Moss", "to_broadcaster_user_login": "moss"})
    assert said == [("twitch", "We're raiding Moss! Come along: https://twitch.tv/moss")]
