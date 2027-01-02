"""Bot Defense (chat/bot_defense.py): hate raids (the same line from several first-time chatters) and Offline Lock,
and Mod Notes (chat/mod_notes.py)."""

import logging
import time

import pytest

from sprigcast.chat import (
    ChatMessage,
    automod,
    bot_defense,
    mod_log,
    mod_notes,
    moderation,
)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def defense(monkeypatch):
    clock = Clock()
    guard = bot_defense.BotDefense(path=None, clock=clock)
    guard.apply({"hate_raid": True, "offline_lock": True}, save=False)
    guard.channel = lambda platform: "mychannel"
    jobs = []
    guard.run = lambda job, *args: jobs.append((job.__name__, args))
    mod = automod.AutoMod(path=None, clock=clock)
    monkeypatch.setitem(bot_defense._ONE, "it", guard)
    monkeypatch.setitem(automod._ONE, "it", mod)
    monkeypatch.setitem(mod_log._ONE, "it", mod_log.ModLog(path=None))
    return guard, mod, clock, jobs


def _line(text, n, platform="twitch", badges=("first",)):
    return ChatMessage(platform=platform, user=f"New{n}", text=text, user_id=f"u{n}", id=f"m{n}", badges=badges)


HATE = "the same hateful line from every account"


def test_the_same_line_from_five_first_time_chatters_is_a_hate_raid(defense):
    guard, mod, _, jobs = defense
    lines = [_line(HATE, n) for n in range(6)]
    assert [mod.check(line) for line in lines[:4]] == [""] * 4 and jobs == []
    assert mod.check(lines[4]) == "raid" and lines[4].ignored == "auto mod"
    assert [name for name, _ in jobs] == ["_shield", "_act"] and jobs[0][1][0] is True
    assert sorted(m.user for m in jobs[1][1][1]) == ["New0", "New1", "New2", "New3", "New4"]
    assert mod.check(lines[5]) == "raid" and jobs[-1][1][1] == [lines[5]]  # whoever joins in goes too
    assert guard.status()["raids"] == 1 and guard.status()["raiding"] == ["twitch"]
    assert mod.status()["rules"] == {"raid": 2}  # (Auto Mod itself is off: Bot Defense has its own switch)


def test_regulars_short_lines_and_different_lines_are_never_a_raid(defense):
    guard, mod, clock, jobs = defense
    for n in range(8):
        assert mod.check(_line("hello all", n)) == ""  # what newcomers type together after a raid
        assert mod.check(_line(HATE, 100 + n, badges=())) == ""  # not first-time chatters
        assert mod.check(_line(f"{n} sloths {HATE}", 200 + n)) == ""  # not the same line
        assert mod.check(_line(HATE, 300 + n, badges=("first", "vip"))) == ""
    for n in range(8):  # the same line, but too far apart
        clock.now += 61
        assert mod.check(_line(HATE, 400 + n)) == ""
    assert mod.check(_line(HATE, 500)) == "" and mod.check(_line(HATE, 500)) == ""  # one account twice is one
    guard.apply({"hate_raid": False}, save=False)
    assert [mod.check(_line(HATE, 600 + n)) for n in range(6)] == [""] * 6 and jobs == []


def test_a_raid_bans_only_accounts_the_place_says_are_new_and_keeps_an_undo(defense, monkeypatch):
    guard, mod, _, _ = defense
    made = {"u0": "2020-01-01T00:00:00Z", "u1": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "u2": ""}
    banned = []
    monkeypatch.setattr(moderation, "account_made", lambda platform, uid: made[uid])
    monkeypatch.setattr(moderation, "act", lambda platform, channel, action, **k: banned.append(
        (platform, action, k["user_id"])) or "")
    raid = bot_defense.Raid("twitch", 0.0)
    guard._act(raid, [_line(HATE, n) for n in range(3)])
    assert banned == [("twitch", "ban", "u1")] and raid.banned == 1
    guard._act(raid, [_line(HATE, 1)])
    assert len(banned) == 1  # never twice
    assert [(b["user"], b["rule"]) for b in mod.bans()] == [("New1", "raid")]
    assert [(r["action"], r["user"], r["why"]) for r in mod_log.one().rows()] == [("ban", "New1", "hate raid")]


def test_shield_mode_goes_off_again_when_the_raid_is_over(defense):
    guard, mod, clock, jobs = defense
    for n in range(5):
        mod.check(_line(HATE, n))
    jobs.clear()
    clock.now += 599
    guard.tick(True)
    assert jobs == []
    clock.now += 2
    guard.tick(True)
    assert [(name, args[0]) for name, args in jobs] == [("_shield", False)] and guard.raids == {}


def test_offline_lock_turns_shield_mode_on_five_minutes_after_the_stream_and_off_when_live(defense):
    guard, _, clock, jobs = defense
    guard.tick(False)  # SprigCast opened while offline: nothing to lock
    clock.now += 4000
    guard.tick(False)
    assert jobs == [] and not guard.locked
    guard.tick(True)
    clock.now += 3600
    guard.tick(False)  # the stream ended
    clock.now += 299
    guard.tick(False)
    assert jobs == []
    clock.now += 1
    guard.tick(False)
    guard.tick(False)
    assert [(name, args[0]) for name, args in jobs] == [("_shield", True)] and guard.status()["locked"]
    guard.tick(True)  # live again
    assert [(name, args[0]) for name, args in jobs] == [("_shield", True), ("_shield", False)] and not guard.locked
    guard.apply({"offline_lock": False}, save=False)
    guard.tick(False)
    clock.now += 1000
    guard.tick(False)
    assert len(jobs) == 2


def test_the_logbook_has_no_names_or_words(defense, caplog, monkeypatch):
    guard, mod, _, _ = defense
    monkeypatch.setattr(moderation, "account_made", lambda platform, uid: time.strftime("%Y-%m-%dT%H:%M:%SZ"))
    monkeypatch.setattr(moderation, "act", lambda *a, **k: "")
    guard.run = lambda job, *args: job(*args) if job.__name__ == "_act" else None
    with caplog.at_level(logging.INFO):
        for n in range(5):
            mod.check(_line(HATE, n))
    assert "hate raid on twitch" in caplog.text and "New1" not in caplog.text and "hateful" not in caplog.text


def test_settings_are_tidied():
    guard = bot_defense.BotDefense(path=None)
    out = guard.apply({"raid_accounts": 1, "offline_after_s": "x", "hate_raid": 1, "extra": 5}, save=False)
    assert out["raid_accounts"] == 3 and out["offline_after_s"] == 300 and out["hate_raid"] is True and "extra" not in out


def test_mod_notes_keep_one_note_a_chatter_a_place_with_back_up_and_clear(tmp_path):
    notes = mod_notes.ModNotes(path=tmp_path / "mod-notes.json")
    assert notes.get("twitch", "Fern", "u1") is None
    assert notes.set("twitch", "Fern", "  asked to stop\nspoilers  ", "u1")["text"] == "asked to stop spoilers"
    notes.set("kick", "Fern", "kind, helps new viewers")
    notes.set("twitch", "FernRenamed", "asked twice now", "u1")  # the same account under a new name: its one note
    assert notes.get("twitch", "anything", "u1")["text"] == "asked twice now"
    assert notes.get("kick", "FERN")["text"] == "kind, helps new viewers"
    assert [(n["place"], n["user"]) for n in notes.all()] == [("twitch", "FernRenamed"), ("kick", "Fern")]
    assert len(notes.all("kick")) == 1
    again = mod_notes.ModNotes(path=tmp_path / "mod-notes.json")
    assert len(again.all()) == 2
    assert again.backup(tmp_path / "copy.json") == 2
    assert again.set("kick", "Fern", "") is None and len(again.all()) == 1  # empty words remove it
    assert again.clear() == 1 and again.all() == [] and mod_notes.ModNotes(path=tmp_path / "mod-notes.json").all() == []
    assert (tmp_path / "copy.json").read_text(encoding="utf-8").count("Fern") >= 2


def _newcomer(n, text, place="twitch"):
    from types import SimpleNamespace

    return SimpleNamespace(platform=place, user=f"new{n}", user_id=f"id{n}", text=text, badges=("first",), room="")


def test_a_friendly_raids_viewers_are_not_a_hate_raid():
    from sprigcast.chat import bot_defense

    guard = bot_defense.BotDefense(path=None)
    guard.apply({"hate_raid": True}, save=False)
    guard.run = lambda *a, **k: None
    guard.friendly_raid("twitch")
    line = "fern raid fern raid fern raid"
    assert not any(guard.line(_newcomer(n, line), line) for n in range(8))
    assert not guard.raids
    assert any(guard.line(_newcomer(n, line, "kick"), line) for n in range(8))  # no raid landed on Kick


def test_commands_and_lines_a_moderator_asked_for_never_count():
    from sprigcast.chat import bot_defense

    guard = bot_defense.BotDefense(path=None)
    guard.apply({"hate_raid": True}, save=False)
    guard.run = lambda *a, **k: None
    assert not any(guard.line(_newcomer(n, "!jointhegiveaway"), "!jointhegiveaway") for n in range(8))
    guard.staff_said("twitch", "Type sloths are the best to enter")
    line = "sloths are the best to enter"
    asked = "type sloths are the best to enter"
    assert not any(guard.line(_newcomer(n, asked), asked) for n in range(8))
    assert any(guard.line(_newcomer(n, line), line) for n in range(8))  # not what was asked for


def test_a_random_tail_does_not_hide_a_hate_raid():
    from sprigcast.chat import bot_defense

    guard = bot_defense.BotDefense(path=None)
    guard.apply({"hate_raid": True}, save=False)
    guard.run = lambda *a, **k: None
    lines = [f"this streamer is the worst ever go away x{n}f{n * 7}" for n in range(6)]
    assert any(guard.line(_newcomer(n, text), text) for n, text in enumerate(lines))


def test_offline_lock_is_kept_when_sprigcast_closes_and_comes_off_at_the_next_go_live(tmp_path):
    """Closed (or updated) while locked: the next start still knows the Shield Mode is Offline Lock's."""
    path = tmp_path / "bot-defense.json"
    clock = Clock()
    first = bot_defense.BotDefense(path=path, clock=clock)
    first.run = lambda job, *args: None
    first.apply({"offline_lock": True}, save=False)
    first.tick(True)
    first.tick(False)
    clock.now += 400
    first.tick(False)
    assert first.locked
    again = bot_defense.BotDefense(path=path, clock=clock)
    jobs = []
    again.run = lambda job, *args: jobs.append((job.__name__, args[0]))
    assert again.locked and again.get()["offline_lock"]
    again.tick(True)  # SprigCast's first look finds the stream live
    assert jobs == [("_shield", False)] and not again.locked
    assert not bot_defense.BotDefense(path=path, clock=clock).locked
    again.tick(True)
    assert len(jobs) == 1


def test_turning_offline_lock_off_while_locked_turns_shield_mode_off(defense):
    guard, _, clock, jobs = defense
    guard.tick(True)
    guard.tick(False)
    clock.now += 400
    guard.tick(False)
    guard.apply({"offline_lock": False}, save=False)
    assert [(name, args[0]) for name, args in jobs] == [("_shield", True), ("_shield", False)] and not guard.locked
    guard.apply({"hate_raid": False}, save=False)
    assert len(jobs) == 2


def test_shield_mode_the_streamer_turned_on_is_left_alone(tmp_path):
    path = tmp_path / "bot-defense.json"
    bot_defense.BotDefense(path=path).apply({"offline_lock": True})
    guard = bot_defense.BotDefense(path=path)
    jobs = []
    guard.run = lambda job, *args: jobs.append(job.__name__)
    guard.tick(True)
    assert jobs == [] and not guard.locked


def test_offline_lock_follows_only_the_twitch_stream(monkeypatch, caplog):
    """Dew 01-01: a YouTube-only live turned Twitch's Shield Mode off ("offline lock: live again")."""
    from sprigcast import chat_bot, chat_extras

    caplog.set_level(logging.INFO, logger="sprigcast.chat_bot")
    monkeypatch.setattr(chat_bot, "_live_since", lambda: 1.0)
    monkeypatch.setattr(chat_bot, "_NOT_TWITCH", [False])
    for places, twitch in (({"youtube"}, False), ({"youtube", "twitch"}, True), (None, True), ({"custom"}, True),
                           ({"youtube", "kick"}, False)):
        monkeypatch.setattr(chat_extras, "live_places", lambda places=places: places)
        assert chat_bot._twitch_live() is twitch, places
    assert caplog.text.count("live, but not on Twitch, so Offline Lock keeps Twitch chat as it is") == 2
    monkeypatch.setattr(chat_bot, "_live_since", lambda: None)
    assert chat_bot._twitch_live() is False
