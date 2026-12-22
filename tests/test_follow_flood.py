"""Follow floods (chat/follow_flood.py, user 2026-12-19 "spam bots and mass follows"): a burst of follows reaches no
plugin, a raid's follows never count, and Shield Mode / removing new accounts only when turned on."""

from __future__ import annotations

from sprigcast.chat import follow_flood
from sprigcast.events import Events, StreamEvent


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _follow(i, platform="twitch"):
    return StreamEvent("follow", platform, user=f"bot{i}", user_id=str(i), id=f"f{i}")


def _setup(**settings):
    clock = Clock()
    jobs = []
    watch = follow_flood.FollowFlood(path=None, clock=clock, run=jobs.append)
    watch.apply({"count": 5, "window_s": 10, "quiet_s": 60, **settings})
    events = Events()
    events.gate = watch.allow
    heard = []
    events.listen(heard.append)
    told = []
    watch.listen(told.append)
    return clock, watch, events, heard, told, jobs


def test_a_burst_of_follows_reaches_no_plugin_and_ends_when_quiet():
    clock, watch, events, heard, told, jobs = _setup()
    for i in range(4):
        events.push(_follow(i))
        clock.now += 1
    assert len(heard) == 4 and not told  # not a flood yet
    for i in range(4, 20):
        assert events.push(_follow(i)) is False
        clock.now += 0.5
    assert len(heard) == 4 and told == [{"what": "started", "platform": "twitch", "follows": 5, "seconds": 0}]
    assert watch.status()["flood"]["twitch"]["follows"] == 20
    events.push(StreamEvent("sub", "twitch", user="fan"))  # other events still go through
    assert heard[-1].kind == "sub"
    events.push(_follow(99, "kick"))  # another place isn't in this flood
    assert heard[-1].platform == "kick"
    clock.now += 61
    watch.tick()
    assert told[-1]["what"] == "ended" and told[-1]["follows"] == 20 and watch.status()["flood"] == {}
    events.push(_follow(100))
    assert heard[-1].user == "bot100"  # a single follow later is fine
    assert jobs == []  # no Shield Mode, no removing: both off by default


def test_a_raid_brings_real_follows():
    clock, _watch, events, heard, told, _jobs = _setup()
    events.push(StreamEvent("raid", "twitch", user="friend", amount=40))
    for i in range(30):
        events.push(_follow(i))
        clock.now += 0.2
    assert len(heard) == 31 and not told


def test_off_or_test_follows_never_held():
    _clock, watch, events, heard, told, _jobs = _setup(enabled=False)
    for i in range(10):
        events.push(_follow(i))
    assert len(heard) == 10 and not told
    watch.apply({"enabled": True, "hold": False})
    for i in range(10, 30):
        events.push(_follow(i))
    assert len(heard) == 30 and told  # seen and told, but not held


def test_shield_and_remove_only_new_accounts(monkeypatch):
    clock, watch, events, _heard, _told, jobs = _setup(shield=True, remove=True, new_days=30)
    import time

    from sprigcast.chat import moderation
    from sprigcast.output import twitch_auth

    modes, blocked = [], []
    monkeypatch.setattr(follow_flood, "_twitch_channel", lambda: "me")
    monkeypatch.setattr(follow_flood, "REMOVE_GAP_S", 0)
    monkeypatch.setattr(twitch_auth, "set_chat_mode", lambda channel, mode, on: modes.append((mode, on)))
    monkeypatch.setattr(twitch_auth, "moderate", lambda channel, action, user_id="": blocked.append(user_id))
    new = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 86400))
    monkeypatch.setattr(moderation, "account_made", lambda platform, uid: "2015-01-01T00:00:00Z" if uid == "2"
                        else new)
    for i in range(6):
        events.push(_follow(i))
    assert len(jobs) == 2
    jobs[0]()
    assert modes == [("shield", True)]
    clock.now += 61
    watch.tick()  # ended: the remove job then stops when the list is done
    jobs[1]()
    assert sorted(blocked) == ["0", "1", "3", "4", "5"]  # account 2 is old: a real viewer, left alone
    jobs[2]()
    assert modes[-1] == ("shield", False)
    assert follow_flood.tidy({"count": 1, "window_s": "x"})["count"] == 5


def test_slow_real_follows_go_through_and_do_not_keep_a_flood_on():
    """(Dew's 0.7 check, 2026-12-22) a follow every few minutes after the burst was held for as long as they came."""
    clock, watch, events, heard, told, _jobs = _setup(count=15, window_s=30, quiet_s=300)
    for i in range(20):
        events.push(_follow(i))
        clock.now += 1
    assert len(heard) == 14
    for i in range(20):  # still coming, slower than what started it: still the flood
        clock.now += 4
        assert events.push(_follow(50 + i)) is False
    for i in range(10):
        clock.now += 120
        watch.tick()
        assert events.push(_follow(100 + i)) is not False
    assert told[-1]["what"] == "ended" and told[-1]["follows"] == 40 and not watch.status()["flood"]
