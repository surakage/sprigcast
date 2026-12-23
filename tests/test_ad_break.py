"""The Ad break countdown store plugin (user, 2026-11-27): Twitch's ad schedule, read with SprigCast's own
sign-in (channel:read:ads), as "Ads in 0:45" before and "Back in 0:30" during."""

from types import SimpleNamespace

import pytest

from sprigcast import plugin_hooks, plugin_store
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture
def ad(tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "ad_break")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    import sys

    module = sys.modules["sprigcast_plugin_ad_break"]
    module.SCHEDULE = module.Schedule()
    yield module
    plugin_hooks.output_changed("stream", None)
    plugin_store.remove(tmp_path / "plugins", "ad_break")
    assert "ad_break" not in known_kinds()


def test_before_and_during_an_ad(ad):
    s = ad.SCHEDULE
    s.take({"next_ad_at": 1000, "last_ad_at": 0, "duration": 90, "snooze_count": 3}, 0.0)
    assert s.state(900.0, 60) is None
    assert s.state(955.0, 60) == ("soon", 45.0, 60)
    assert s.state(1030.0, 60) == ("during", 60.0, 90.0)  # began before the next read
    s.take({"next_ad_at": 4600, "last_ad_at": 1000, "duration": 90}, 1.0)
    assert s.state(1060.0, 60) == ("during", 30.0, 90.0) and s.state(1100.0, 60) is None
    w = ad.card_words({"during_text": "Ads are playing"}, "during", 30.0, 90.0)
    assert w.big == "Back in 0:30" and w.small == "Ads are playing" and w.badge == "hourglass"
    assert ad.card_words({}, "soon", 44.2, 60).big == "Ads in 0:45"


def test_read_only_while_live_with_a_countdown_and_more_often_near_an_ad(ad, monkeypatch):
    from sprigcast.output import twitch_auth

    calls = []
    monkeypatch.setattr(twitch_auth, "helix_get", lambda path_for, scope=None: calls.append((path_for("42"), scope))
                        or {"data": [{"next_ad_at": 10_000, "duration": 60}]})
    started = []
    monkeypatch.setattr(ad.threading, "Thread", lambda target, **k: SimpleNamespace(start=lambda: started.append(1)
                                                                                      or target()))
    api = SimpleNamespace(col=SimpleNamespace(sources=[]))
    ad.look_now(api)
    api.col.sources = [SimpleNamespace(kind="ad_break")]
    ad.look_now(api)  # off air
    assert calls == []
    plugin_hooks.output_changed("stream", 1.0)
    ad.look_now(api)
    assert calls == [("/channels/ads?broadcaster_id=42", "channel:read:ads")] and ad.SCHEDULE.next_ad == 10_000
    ad.look_now(api)
    assert len(calls) == 1  # not again so soon
    assert ad.SCHEDULE.due(ad.SCHEDULE.read_at + 11, 10_000 - 60)  # close to the ad: every 10 s
    assert not ad.SCHEDULE.due(ad.SCHEDULE.read_at + 11, 5_000)


def test_signed_in_before_the_permission_says_so(ad, monkeypatch):
    from sprigcast.output import twitch_auth

    monkeypatch.setattr(twitch_auth, "_load", lambda: {"scope": ["user:write:chat"], "user_id": "1",
                                                       "access_token": "t", "expires_at": 9e12})
    ad._read()
    assert "Connect Twitch again" in ad.SCHEDULE.problem
    source = create_source("ad_break", "a", {})
    clear = source.video_frame()
    assert not clear[..., 3].any() and "Connect Twitch again" in source.status


def test_the_card_shows_around_an_ad(ad, monkeypatch):
    now = [5000.0]
    monkeypatch.setattr(ad.time, "time", lambda: now[0])
    ad.SCHEDULE.take({"next_ad_at": 5030, "duration": 60}, 0.0)
    source = create_source("ad_break", "a", {})
    card = source.video_frame()
    assert card is not None and card[..., 3].any()
    assert source.video_frame() is None
    now[0] = 5200.0
    assert not source.video_frame()[..., 3].any()


def test_an_ad_while_the_stream_ends_says_ending_in(ad, monkeypatch):
    """(user 2026-12-13) "when on the ending scene need to change the ad break from back in to Ending in"."""
    from sprigcast import community

    assert ad.card_words({}, "during", 30.0, 90.0, True).big == "Ending in 0:30"
    now = [5040.0]
    monkeypatch.setattr(ad.time, "time", lambda: now[0])
    ad.SCHEDULE.take({"next_ad_at": 4600, "last_ad_at": 5000, "duration": 90}, 0.0)
    source = create_source("ad_break", "a", {})
    back = source.video_frame()
    community.ending_changed({"step": "ad", "seconds": 90})  # Break & End Guard's ending: at once
    assert ad.ending()
    ending = source.video_frame()
    assert ending is not None and back.shape == ending.shape  # one box for both words
    community.ending_changed({"step": "stopped"})
    assert not ad.ending()
    # no guard: the Ending bloom on air says it, read on the schedule's look (live only)
    end = SimpleNamespace(id="b2", name="Ending")
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="ad_break")], active_scenes={"main": "b2"}),
                          _blooms=lambda: [SimpleNamespace(id="b1", name="Live Gameplay"), end])
    monkeypatch.setattr(ad.SCHEDULE, "due", lambda *a: False)
    plugin_hooks.output_changed("stream", 1.0)
    ad.look_now(api)
    assert ad.ending()
    api.col.active_scenes["main"] = "b1"
    ad.look_now(api)
    assert not ad.ending()
    api.col.active_scenes["main"] = "b2"
    ad.look_now(api)
    plugin_hooks.output_changed("stream", None)
    ad.look_now(api)  # stream over: the next one starts as "Back in"
    assert not ad.ending()


def test_twitch_ad_began_event_shows_back_in_at_once(ad):
    from sprigcast.events import EVENTS, StreamEvent

    s = ad.SCHEDULE
    s.take({"next_ad_at": 1000, "duration": 90}, 0.0)
    s.began(60.0, 2000.0, 50.0)
    assert s.state(2010.0, 60) == ("during", 50.0, 60.0)
    assert not s.due(50.0 + 59, 2059.0) and s.due(50.0 + 60, 2060.0)  # read again as it ends
    s.began(float("nan"), 3000.0, 60.0)  # nonsense from the platform changes nothing
    assert s.last_ad == 2000.0
    EVENTS.push(StreamEvent("ad", "twitch", amount=30, test=True))  # a test alert isn't a real ad
    assert s.last_ad == 2000.0
    EVENTS.push(StreamEvent("ad", "twitch", amount=30))
    assert s.duration == 30.0 and s.last_ad > 2000.0


def test_reads_less_often_when_the_next_ad_is_far(ad):
    s = ad.SCHEDULE
    s.take({"next_ad_at": 10_000, "duration": 60}, 0.0)
    assert not s.due(ad.READ_EVERY_S, 1000.0)  # 9,000 s to go: every 2 minutes
    assert s.due(ad.READ_FAR_S, 1000.0)
    assert s.due(ad.READ_EVERY_S, 9500.0)  # 500 s to go: every 30 s again


def test_steps_list_each_setting_once(ad):
    cls = ad.AdBreakSource
    keys = [k for _title, step in cls.steps for k in step]
    assert len(keys) == len(set(keys)) and set(keys) <= set(cls.defaults)


def test_snooze_pushes_the_next_ad_back_and_says_so(ad, monkeypatch):
    """User 2026-12-23 "yes on snooze": Twitch's Snooze Next Ad, with the snoozes left in plain words."""
    from sprigcast.control.native import ApiError
    from sprigcast.output import twitch_auth

    sent = []

    def answer(method, path_for, body=None, scope=None, **_k):
        sent.append((method, path_for("42"), body, scope))
        return {"data": [{"snooze_count": "2", "snooze_refresh_at": "1700003600", "next_ad_at": str(int(ad.time.time()) + 450)}]}

    monkeypatch.setattr(twitch_auth, "helix_send", answer)
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="ad_break")]))
    said = ad._snooze(api, {})
    assert sent == [("POST", "/channels/ads/schedule/snooze?broadcaster_id=42", None, "channel:manage:ads")]
    assert said["snoozesLeft"] == 2 and said["said"].startswith("Next ad pushed back 5 minutes: in 7:")
    assert said["said"].endswith("2 snoozes left.") and ad.SCHEDULE.next_ad > ad.time.time() + 400
    assert ad.snooze_words({"snooze_count": 0}) == "Next ad pushed back 5 minutes. No snoozes left."
    assert "channel:manage:ads" in twitch_auth.SCOPES.split()

    def no_more(*_a, **_k):
        raise twitch_auth.TwitchAuthError("The broadcaster has no snoozes left")

    monkeypatch.setattr(twitch_auth, "helix_send", no_more)
    with pytest.raises(ApiError) as caught:
        ad._snooze(api, {})
    assert caught.value.message.startswith("No snoozes left right now")
    assert "Snooze Next Ad" in [label for label, _fn in _menu_of(ad, api)]
    assert ad._run_hotkey(api, ad.SNOOZE_HOTKEY).startswith("No snoozes left")  # the status bar says why


def _menu_of(ad, api):
    found = []
    ad._menu(api, SimpleNamespace(kind="ad_break"), lambda label, fn: found.append((label, fn)))
    return found


def test_pause_snoozes_each_ad_as_it_comes_until_resumed(ad, monkeypatch):
    """User 2026-12-23 "pause breaks and resume it back": Twitch has no pause, so a paused countdown snoozes
    each ad as it comes near, while Twitch has snoozes; Resume, or the stream ending, lets them run."""
    snoozed = []
    monkeypatch.setattr(ad, "_snooze", lambda api, data: snoozed.append(1) or {"said": "", "snoozesLeft": 1})
    monkeypatch.setattr(ad.threading, "Thread", lambda target, **k: SimpleNamespace(start=target))
    api = SimpleNamespace(col=SimpleNamespace(sources=[SimpleNamespace(kind="ad_break", settings={"lead": 60})]))
    now = ad.time.time()
    ad.SCHEDULE.take({"next_ad_at": now + 70, "duration": 60, "snooze_count": 3}, ad.time.monotonic())
    ad._hold_off(api)
    assert snoozed == []  # not paused
    assert ad._pause(api, {})["paused"] and "Ads paused" in ad.pause_words(True)
    labels = [label for label, _fn in _menu_of(ad, api)]
    assert "Resume Ads" in labels
    ad._hold_off(api)
    assert snoozed == [1]  # 70 s off, within the Lead plus 15 s
    ad._hold_off(api)
    assert snoozed == [1]  # one try at a time
    ad.SCHEDULE.snoozes = 0
    ad.PAUSE["tried"] = -1e9
    ad._hold_off(api)
    assert snoozed == [1]  # none left: the ad runs
    assert not ad._pause(api, {"on": False})["paused"]
    assert "Pause Ads" in [label for label, _fn in _menu_of(ad, api)]
