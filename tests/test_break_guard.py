"""The Break & End Guard store plugin (user, 2026-11-27): breaks while live on your Break bloom, then back, and a
heads-up before the stream limit. Never stops the stream; off air ends everything."""

import time
from types import SimpleNamespace

import pytest

from sprigcast import plugin_hooks, plugin_store
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")

M = 60.0


@pytest.fixture
def bg(tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "break_guard")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    import sys

    module = sys.modules["sprigcast_plugin_break_guard"]
    module.GUARD = module.Guard()
    yield module
    plugin_hooks.output_changed("stream", None)
    plugin_store.remove(tmp_path / "plugins", "break_guard")
    assert "break_guard" not in known_kinds()


def kinds(events):
    return [e[0] for e in events]


def test_a_break_every_hour_with_a_warning_then_back(bg):
    g, s = bg.GUARD, {"every": 60, "warn": 5, "break_minutes": 5, "limit": 240, "end_warn": 15}
    assert g.tick(s, None, 0) == []
    assert g.tick(s, 0.0, 10) == []
    assert kinds(g.tick(s, 0.0, 55 * M)) == ["break_soon"]
    assert g.card(s, 55 * M) == ("soon", 5 * M)
    assert g.tick(s, 0.0, 56 * M) == []  # warned once
    assert kinds(g.tick(s, 0.0, 60 * M)) == ["break_start"]
    assert g.card(s, 62 * M)[0] == "break"
    assert kinds(g.tick(s, 0.0, 65 * M)) == ["break_end"] and g.card(s, 65 * M) is None
    assert g.next_break == 125 * M  # an hour after the break ended


def test_the_end_warning_one_more_hour_and_skipped_breaks(bg):
    g, s = bg.GUARD, {"every": 60, "warn": 5, "break_minutes": 5, "limit": 120, "end_warn": 15}
    g.tick(s, 0.0, 1)
    for t in (55, 60, 65):
        g.tick(s, 0.0, t * M)
    assert g.next_break is None  # the next one would run into the end warning
    assert kinds(g.tick(s, 0.0, 105 * M)) == ["end_soon"]
    g.later(3600, 106 * M, end=True)
    assert g.tick(s, 0.0, 120 * M) == []
    assert kinds(g.tick(s, 0.0, 165 * M)) == ["end_soon"]
    assert kinds(g.tick(s, 0.0, 180 * M)) == ["end"]
    assert g.tick(s, 0.0, 181 * M) == []


def test_asks_first_when_not_by_itself_and_off_air_ends_it(bg):
    g, s = bg.GUARD, {"every": 30, "auto_break": False, "limit": 0}
    g.tick(s, 0.0, 1)
    assert kinds(g.tick(s, 0.0, 30 * M)) == ["ask_break"]
    assert g.tick(s, 0.0, 31 * M) == [] and g.next_break == 60 * M  # asked again in 30 minutes
    g.start(s, 32 * M)
    assert kinds(g.tick(s, None, 33 * M)) == ["break_over"] and g.card(s, 33 * M) is None


def _api(bg, active):
    bloom = lambda i, n: SimpleNamespace(id=i, name=n, kind="show")  # noqa: E731
    blooms = [bloom("main", "Main"), bloom("brb", "Be right back (break)")]
    shown = []
    col = SimpleNamespace(sources=[SimpleNamespace(kind="break_guard", settings={})], scenes=blooms,
                          active_scenes=dict(active))
    host = SimpleNamespace(commit=lambda what: shown.append(dict(col.active_scenes)), _saved_note=lambda *a, **k: None)

    def show(data):
        col.active_scenes = {"h": data["bloom"]}
        shown.append(dict(col.active_scenes))

    api = SimpleNamespace(col=col, host=host, _blooms=lambda: blooms, bloom_show=show,
                          _bloom=lambda data: next(b for b in blooms if b.name == data["bloom"]))
    return api, shown


def test_a_break_shows_the_break_bloom_then_puts_things_back(bg, monkeypatch):
    from sprigcast.control.native import _PLUGIN_ACTIONS

    monkeypatch.setattr(bg, "send_event", lambda *a: None)
    api, shown = _api(bg, {"h": "main"})
    got = _PLUGIN_ACTIONS["break.start"].run(api, {"minutes": 2})
    assert got["onBreak"] and 100 < got["breakLeft"] <= 120 and shown[-1] == {"h": "brb"}
    got = _PLUGIN_ACTIONS["break.end"].run(api, {})
    assert not got["onBreak"] and shown[-1] == {"h": "main"}


def test_a_second_start_on_the_break_still_goes_back_to_where_you_were(bg, monkeypatch):
    """User 2026-12-07: "did not go back to the scene it switched from it just switched back to the be right back"."""
    monkeypatch.setattr(bg, "send_event", lambda *a: None)
    api, shown = _api(bg, {"h": "main"})
    bg.begin_break(api, {})
    bg.begin_break(api, {})  # started again while on the Break bloom
    assert shown[-1] == {"h": "brb"}
    bg.finish_break(api, {})
    assert shown[-1] == {"h": "main"}


def test_the_card_counts_down_with_a_vine(bg, monkeypatch):
    clock = [5000.0]
    monkeypatch.setattr(bg.time, "monotonic", lambda: clock[0])
    source = create_source("break_guard", "b", {})
    clear = source.video_frame()
    assert clear is not None and not clear[..., 3].any()
    bg.GUARD.start({}, 5000.0, 300.0)
    words = bg.card_words({"text": "Back in", "label": "Be right back"}, "break", 272.0, 300.0)
    assert words.big == "Back in 4:32" and words.small == "Be right back" and 0.9 < words.vine < 0.91
    first = source.video_frame()
    assert first is not None and first[..., 3].any()
    assert source.video_frame() is None  # same second
    clock[0] += 1
    assert source.video_frame() is not None


def test_halfway_gives_one_break_at_the_middle(bg):
    """User 2026-12-05: a 1 hour stream, a break at 30 minutes, a 2 minute warning, a 3 minute break."""
    g = bg.GUARD
    s = {"halfway": True, "warn": 2, "break_minutes": 3, "limit": 60, "end_warn": 1, "goodbye_minutes": 0}
    g.tick(s, 0.0, 1)
    assert g.next_break == 30 * M
    assert kinds(g.tick(s, 0.0, 28 * M)) == ["break_soon"]
    assert kinds(g.tick(s, 0.0, 30 * M)) == ["break_start"] and g.next_break is None  # the one break
    assert kinds(g.tick(s, 0.0, 33 * M)) == ["break_end"]
    assert kinds(g.tick(s, 0.0, 59 * M)) == ["end_soon"]
    assert g.card(s, 59 * M + 1) == ("end", 59.0)
    words = bg.card_words(s, "end", 59.0, 0.0)
    assert words.big == "Stream ends in 0:59"
    assert kinds(g.tick(s, 0.0, 60 * M)) == ["end"]


def test_the_ending_goes_ad_then_raid_then_offline_and_stop_stays_live(bg):
    g, now = bg.GUARD, 3600.0
    s = {"limit": 60, "end_warn": 1, "every": 0}
    g.tick(s, 0.0, 1)
    g.finish("ad", 180.0, now)
    assert kinds(g.tick(s, 0.0, now + 179)) == ["end_soon", "end"]  # the limit itself; the ad still runs
    assert g.answer(now + 179)["ending"] == "ad"
    assert ("finish_next", "ad") in g.tick(s, 0.0, now + 180)
    g.finish("raid", bg.RAID_WAIT_S, now + 181)
    assert ("finish_next", "raid") in g.tick(s, 0.0, now + 181 + bg.RAID_WAIT_S)
    g.finish("wait", 90.0, now + 300)
    assert g.stop_finish() and g.answer(now + 301)["ending"] is None
    g.finish("offline", 0.0, now + 302)  # a worker answering after Stop doesn't start it again
    assert g.tick(s, 0.0, now + 400) == []


def test_the_raid_is_timed_inside_the_ad_so_the_stream_ends_when_the_ad_does(bg):
    """(user 2026-12-20) "the raiding should be timed with the ads, so the stream ends when the break timer ends"."""
    g, now = bg.GUARD, 3600.0
    s = {"limit": 60, "end_warn": 1, "every": 0}
    g.tick(s, 0.0, 1)
    g.finish_within("ad", 180.0, now)
    raid_at = now + 180 - bg.RAID_LEAD_S  # 100 s before the ad runs out
    assert ("finish_next", "ad") not in g.tick(s, 0.0, raid_at - 1)
    assert ("finish_next", "ad") in g.tick(s, 0.0, raid_at)
    wait = g.raid_wait(raid_at + 2)  # Twitch took 2 s to say who's live
    assert wait == 98 and wait >= bg.RAID_WAIT_S
    g.finish("raid", wait, raid_at + 2)
    assert ("finish_next", "raid") in g.tick(s, 0.0, now + 180)  # offline as the ad's timer runs out
    # nobody to raid: still offline with the ad, not before it
    assert g.ending_left(raid_at) == bg.RAID_LEAD_S
    # a short ad (or No-ad wait): the raid starts at once and the stream ends when it has gone through
    g.finish_within("wait", 60.0, now + 1000)
    assert ("finish_next", "wait") in g.tick(s, 0.0, now + 1000)
    assert g.raid_wait(now + 1000) == bg.RAID_WAIT_S


def test_the_raid_card_shows_the_whole_name_game_and_countdown(bg):
    bg.GUARD.raiding, bg.GUARD.raiding_game = "Basylen", "Hollow Knight: Silksong"
    words = bg.card_words(bg.BreakGuardSource.defaults, "raid", 85.0, 95.0)
    assert (words.big, words.small, words.eyebrow, words.chip) == ("Basylen", "Hollow Knight: Silksong",
                                                                   "Raid in 1:25", "Next Stop")
    bg.GUARD.raiding_game = ""
    assert bg.card_words(bg.BreakGuardSource.defaults, "raid", 85.0, 95.0).small == "Thanks for hanging out"
    bg.GUARD.raiding = bg.GUARD.raiding_game = ""


def _ending_api(bg, monkeypatch):
    events, stopped = [], []
    monkeypatch.setattr(bg, "send_event", lambda api, name, data: events.append((name, data)))
    monkeypatch.setattr(bg, "_off_thread", lambda job, name: job())
    monkeypatch.setattr(bg, "_twitch_live", lambda api: True)
    api, _shown = _api(bg, {"h": "main"})
    api.host.stop_stream = lambda: stopped.append(True)
    return api, events, stopped


def test_no_ad_from_twitch_waits_90_seconds_then_raids_the_first_live_channel(bg, monkeypatch):
    from sprigcast.output import twitch_auth

    api, events, stopped = _ending_api(bg, monkeypatch)

    def no_ad(seconds):
        raise twitch_auth.TwitchAuthError("To start a commercial, the broadcaster must be an affiliate")

    looked, raided = [], []
    target = {"id": "22", "login": "friendtwo", "name": "FriendTwo", "viewers": 3, "game": "Slime Rancher",
              "list": "raid box"}
    from sprigcast import community

    said = []
    monkeypatch.setattr(community, "say", said.append)
    heard = []
    monkeypatch.setattr(community, "_ENDING_WATCHERS", [heard.append])
    monkeypatch.setattr(twitch_auth, "twitch_channel",
                        lambda login: {"profile_image_url": f"https://pics/{login}.png"})
    monkeypatch.setattr(twitch_auth, "start_ad", no_ad)
    monkeypatch.setattr(twitch_auth, "find_raid", lambda names, **kw: looked.append(list(names)) or target)
    monkeypatch.setattr(twitch_auth, "start_raid", lambda t: raided.append(t["id"]) or t["name"])
    settings = {**bg.BreakGuardSource.defaults, "raid_to": "friendone, friendtwo"}
    bg.begin_ending(api, settings)
    assert bg.GUARD.finish_step == "wait" and ("end.changed", {"step": "wait", "seconds": 90}) in events
    bg.begin_raid(api, settings)
    assert looked == [["friendone", "friendtwo"]] and raided == ["22"] and bg.GUARD.finish_step == "raid"
    assert ("end.changed", {"step": "raid", "seconds": 95, "raid": "FriendTwo", "raidLogin": "friendtwo",
                             "list": "raid box", "game": "Slime Rancher", "viewers": 3,
                             "picture": "https://pics/friendtwo.png"}) in events
    assert [d["step"] for d in heard] == ["start", "wait", "raid"]  # the window's ending card hears each step
    shown = bg.GUARD.card(settings, time.monotonic())
    assert shown[0] == "raid"
    words = bg.card_words(settings, *shown, 0.0)
    assert words.big == "FriendTwo" and words.small == "Slime Rancher" and words.eyebrow.startswith("Raid in")
    # User 2026-12-08: chat hears it, as StreamBridge's raid does
    assert said == [bg.END_MESSAGE, "Next stop: FriendTwo playing Slime Rancher! Come with us: https://twitch.tv/friendtwo"]
    monkeypatch.setattr(bg, "output_since", lambda what: 0.0)
    bg.go_offline(api)
    assert stopped == [True]


def test_a_break_runs_a_three_minute_ad(bg, monkeypatch):
    from sprigcast.output import twitch_auth

    api, events, _stopped = _ending_api(bg, monkeypatch)
    asked = []
    monkeypatch.setattr(twitch_auth, "start_ad", lambda seconds: asked.append(seconds) or seconds)
    timers = []

    class Timer:  # the ad's end, without waiting three minutes
        def __init__(self, seconds, fn, args):
            timers.append(seconds)
            self.daemon, self.go = False, lambda: fn(*args)

        def start(self):
            self.go()

    monkeypatch.setattr(bg.threading, "Timer", Timer)
    bg.begin_break(api, {**bg.BreakGuardSource.defaults, "break_minutes": 3}, 3)
    assert asked == [180] and ("ad.started", {"seconds": 180, "during": "break"}) in events
    assert timers == [180.0] and ("ad.ended", {"seconds": 180, "during": "break"}) in events


def test_viewers_suggest_raids_with_channel_points(bg, monkeypatch):
    from sprigcast.output import twitch_auth

    bg.GUARD.tick(bg.BreakGuardSource.defaults, 1.0, 1.0)  # a stream starts: no picks yet
    channels = {"pal": {"id": "5", "login": "pal", "display_name": "Pal"},
                "streamer": {"id": "1", "login": "streamer", "display_name": "Streamer"}}
    settled, said = [], []
    monkeypatch.setattr(twitch_auth, "twitch_channel", lambda n: channels.get(n))
    monkeypatch.setattr(twitch_auth, "settle_redemption", lambda r, v, keep: settled.append((v, keep)) or True)
    monkeypatch.setattr(twitch_auth, "send_chat", lambda ch, text: said.append(text))
    picks = bg.RaidPicks()
    picks.reward, picks.login = "rw", "streamer"

    def redeem(viewer, text, reward="rw"):
        picks.settle(SimpleNamespace(user_id=viewer, user=f"V{viewer}", text=text, reward=reward))

    redeem("10", "@Pal please")
    redeem("10", "nobodyhere")  # one each per stream
    redeem("11", "pal")  # already listed
    redeem("12", "nobodyhere")
    redeem("13", "streamer")
    assert bg.GUARD.picks == ["pal"]
    assert settled == [("10", True), ("10", False), ("11", False), ("12", False), ("13", False)]
    assert said[0] == "V10, added Pal to tonight's raid list." and "already suggested" in said[1]
    assert "couldn't find" in said[3] and "this channel" in said[4]

    seen = []
    monkeypatch.setattr(bg, "_off_thread", lambda job, name: seen.append(name))
    picks.heard(None, SimpleNamespace(reward="other"))
    picks.heard(None, SimpleNamespace(reward="rw"))
    assert seen == ["pick"]

    looked = []
    monkeypatch.setattr(bg, "_twitch_live", lambda api: True)
    monkeypatch.setattr(bg, "_off_thread", lambda job, name: job())
    monkeypatch.setattr(twitch_auth, "find_raid", lambda names, **kw: looked.append(list(names)))
    bg.begin_raid(SimpleNamespace(), {**bg.BreakGuardSource.defaults, "raid_to": "friend"})
    assert looked == [["friend", "pal"]]
    bg.GUARD.tick(bg.BreakGuardSource.defaults, None, 2.0)  # off air: tonight's picks clear
    assert bg.GUARD.picks == [] and bg.GUARD.pickers == set()


def _tiktok_api(bg, places):
    stopped, started = [], []

    def stop(pid):
        stopped.append(pid)
        next(p for p in places if p["id"] == pid)["on"] = False

    def start(pid):
        started.append(pid)
        next(p for p in places if p["id"] == pid)["on"] = True

    scenes = [SimpleNamespace(id="s1", name="Starting Soon"), SimpleNamespace(id="s2", name="Gameplay"),
              SimpleNamespace(id="s3", name="BRB")]
    api = SimpleNamespace(_places_now=lambda: places, host=SimpleNamespace(stop_place=stop, start_place=start),
                          col=SimpleNamespace(scenes=scenes, active_scenes={"main": "s1"}))
    return api, stopped, started


def test_tiktok_is_never_stopped_or_started_now(bg, monkeypatch):
    # User 2026-12-11: "Turn all TikTok actions off", even for older settings that asked for them.
    places = [{"id": "tw", "service": "twitch", "on": True}, {"id": "tt", "service": "tiktok", "on": True}]
    api, stopped, started = _tiktok_api(bg, places)
    s = {**bg.BreakGuardSource.defaults, "tiktok_after_starting": True, "tiktok_breaks": True,
         "tiktok_off_at_ending": True}
    bg._tiktok_off.clear()
    bg._stream_seen[0] = None
    monkeypatch.setattr(bg, "output_since", lambda what: 5.0 if what == "stream" else None)
    bg.look_tiktok_and_clip(api, s)  # live on Starting Soon
    api.col.active_scenes["main"] = "s3"
    bg.look_tiktok_and_clip(api, s)
    assert stopped == [] and started == [] and places[1]["on"]
    assert bg.TIKTOK_ACTIONS is False


def test_tiktok_waits_through_starting_soon_stops_for_breaks_and_at_the_ending(bg, monkeypatch):
    monkeypatch.setattr(bg, "TIKTOK_ACTIONS", True)  # the old path, kept in case TikTok returns
    places = [{"id": "tw", "service": "twitch", "on": True}, {"id": "tt", "service": "tiktok", "on": True}]
    api, stopped, started = _tiktok_api(bg, places)
    s = {**bg.BreakGuardSource.defaults, "tiktok_after_starting": True}
    bg._tiktok_off.clear()
    bg._stream_seen[0] = None
    monkeypatch.setattr(bg, "output_since", lambda what: 5.0 if what == "stream" else None)
    bg.look_tiktok_and_clip(api, s)  # live on Starting Soon: TikTok waits
    assert stopped == ["tt"] and started == []
    bg.look_tiktok_and_clip(api, s)
    assert started == []
    api.col.active_scenes["main"] = "s2"
    bg.look_tiktok_and_clip(api, s)  # Gameplay: TikTok joins
    assert started == ["tt"]
    assert bg.tiktok_off(api, "break") and stopped == ["tt", "tt"]
    bg.tiktok_back(api, "break")
    assert started == ["tt", "tt"]
    places[0]["on"] = False  # TikTok alone: never stopped (it would end the stream)
    assert not bg.tiktok_off(api, "end") and stopped == ["tt", "tt"]


def test_the_raid_clip_plays_once_on_the_ending_bloom_and_holds_your_clips(bg, monkeypatch):
    import sys

    from sprigcast.output import clip_page

    held = []
    monkeypatch.setitem(sys.modules, "sprigcast_plugin_clip_player", SimpleNamespace(hold=held.append))
    monkeypatch.setattr(clip_page, "url", lambda clip: f"http://localhost:1/clip?id={clip}")
    monkeypatch.setattr(clip_page, "stop", lambda: None)
    monkeypatch.setattr(bg, "output_since", lambda what: 5.0 if what == "stream" else None)
    calls = []
    ending = SimpleNamespace(id="end1", name="Ending")

    def item_show(data):
        calls.append(("show", data))
        raise bg.ApiError("not_found", "not there")

    api = SimpleNamespace(col=SimpleNamespace(sources=[], scenes=[ending]),
                          _bloom=lambda d: ending, _blooms=lambda: [ending],
                          source_new=lambda d: calls.append(("new", d)) or {"id": "browser-9"},
                          source_set=lambda d: calls.append(("set", d)),
                          item_show=item_show, item_add=lambda d: calls.append(("add", d)),
                          item_hide=lambda d: calls.append(("hide", d)),
                          layout_get=lambda d: {"shapes": {
                              "horizontal": {"canvas": {"width": 1920, "height": 1080}, "items": [
                                  {"kind": "clip_player", "box": {"x": 600, "y": 200, "width": 800, "height": 450}}]},
                              "vertical": {"canvas": {"width": 1080, "height": 1920}, "items": []}}},
                          item_place=lambda d: calls.append(("place", d)))
    bg._raid_clip.clear()
    bg.show_raid_clip(api, bg.BreakGuardSource.defaults, {"id": "Clip1", "seconds": 20.0})
    assert calls[0][0] == "new" and calls[0][1]["settings"]["url"] == "http://localhost:1/clip?id=Clip1"
    assert ("add", {"source": "browser-9", "bloom": "end1"}) in calls and held == [True]
    placed = {d["shape"]: d for kind, d in calls if kind == "place"}
    assert (placed["horizontal"]["x"], placed["horizontal"]["y"], placed["horizontal"]["bounds_width"]) == (600, 200, 800)
    assert placed["horizontal"]["bounds"] == "fit"  # in the clip player's window
    v = placed["vertical"]  # no clip player there: 16:9, 60% wide, in the middle
    assert round(v["bounds_width"]) == 648 and round(v["x"]) == 216 and round(v["y"] + v["bounds_height"] / 2) == 960
    bg._raid_clip["until"] = 0.0  # its time is up: hidden, your clips go on
    bg._stream_seen[0] = 5.0
    bg.look_tiktok_and_clip(api, bg.BreakGuardSource.defaults)
    assert ("hide", {"item": "browser-9", "bloom": "end1"}) in calls and held == [True, False]
    assert ("set", {"source": "browser-9", "settings": {"url": "about:blank"}}) in calls


def test_end_in_moves_the_limit_sooner(bg):
    """Dew, 2026-12-05: the 30-minute shortest limit made the ending slow to test; end.in brings it closer."""
    g, s = bg.GUARD, {"every": 0, "limit": 240, "end_warn": 15, "goodbye_minutes": 0}
    assert not g.end_in(60, 0)  # not live yet
    g.tick(s, 0.0, 1)
    assert g.end_in(30, 10 * M)
    assert kinds(g.tick(s, 0.0, 10 * M + 1)) == ["end_soon"]
    assert kinds(g.tick(s, 0.0, 10 * M + 31)) == ["end"]


def test_stop_recording_too_is_off_unless_turned_on(bg, monkeypatch):
    """User 2026-12-05: a switch so the ending also stops a recording (off: the recording keeps going)."""
    api, _events, stopped = _ending_api(bg, monkeypatch)
    recording = [{"path": "x.mkv"}]
    api.host.record_status = lambda: recording[0]
    api.host.stop_record = lambda: recording.__setitem__(0, None)
    monkeypatch.setattr(bg, "output_since", lambda what: 0.0)
    bg.go_offline(api, dict(bg.BreakGuardSource.defaults))
    assert stopped == [True] and recording[0] is not None
    bg.go_offline(api, {**bg.BreakGuardSource.defaults, "stop_recording": True})
    assert recording[0] is None


def test_an_empty_break_bloom_setting_finds_be_right_back(bg):
    """Dew, build 48: "NC Be Right Back" (and SprigCast's own "Be right back") wasn't found, only "break"/"brb"."""
    blooms = [SimpleNamespace(name="NC Just Chatting"), SimpleNamespace(name="NC Be Right Back")]
    api = SimpleNamespace(_blooms=lambda: blooms)
    assert bg.find_bloom(api, "", bg.BREAK_WORDS) is blooms[1]


def test_the_warning_cards_show_for_ten_seconds_at_each_quarter(bg):
    """User 2026-12-08: not on screen the whole time; picked exact quarters (15 min: 15:00, 11:15, 7:30, 3:45)."""
    g, s = bg.GUARD, {"every": 0, "limit": 60, "end_warn": 15}
    g.tick(s, 0.0, 1)
    assert kinds(g.tick(s, 0.0, 45 * M)) == ["end_soon"]
    shown = [t for t in range(45 * 60, 60 * 60) if g.card(s, float(t)) is not None]
    starts = [t for t in shown if t - 1 not in shown]
    # seconds left when each one starts: the quarters, then the last 30 s before the Goodbye bloom (3 min) and the end
    assert [60 * 60 - t for t in starts] == [15 * 60, 675, 450, 225, 210, 30]
    assert len(shown) == 4 * 10 + 31 + 30
    assert g.card({**s, "card_times": "always"}, 50 * M) == ("end", 10 * M)
    assert g.card({**s, "show_end_in": False}, 45 * M) is None  # its own switch, apart from the break card's


def test_the_card_stays_up_for_the_last_30_seconds_before_each_switch(bg):
    """(user 2026-12-20 "show the timer fully when 30 seconds remain ... it switch on me without warning") a break,
    the Goodbye bloom and the end each get the whole last 30 s on the card."""
    g, s = bg.GUARD, {"every": 60, "warn": 5, "limit": 240, "end_warn": 15, "goodbye_minutes": 3}
    g.tick(s, 0.0, 1)
    g.tick(s, 0.0, 55 * M)  # the break's warning
    assert all(g.card(s, 60 * M - left) == ("soon", left) for left in range(1, 31))
    assert g.card(s, 60 * M - 40) is None  # between the quarters, more than 30 s out
    g2, s2 = bg.Guard(), {"every": 0, "limit": 60, "end_warn": 15, "goodbye_minutes": 3}
    g2.tick(s2, 0.0, 1)
    g2.tick(s2, 0.0, 45 * M)
    assert all(g2.card(s2, 57 * M - left)[0] == "end" for left in range(0, 31))  # before the Goodbye bloom
    assert all(g2.card(s2, 60 * M - left)[0] == "end" for left in range(1, 31))  # before the end
    assert g2.card({**s2, "goodbye_minutes": 0}, 57 * M - 20) is None  # no Goodbye bloom: nothing to warn of


def test_a_late_warning_still_shows_first(bg):
    g, s = bg.GUARD, {"every": 0, "limit": 60, "end_warn": 15}
    g.tick(s, 0.0, 1)
    g.tick(s, 0.0, 30 * M)
    g.end_in(8 * M, 30 * M)  # the limit moved closer: 8 minutes left, between the quarters
    assert kinds(g.tick(s, 0.0, 30 * M + 1)) == ["end_soon"]
    assert g.card(s, 30 * M + 5)[0] == "end"
    assert g.card(s, 30 * M + 60) is None  # (7:30 left is a quarter: it shows again then)


def test_stop_on_the_ending_goes_back_to_the_bloom_you_were_on(bg, monkeypatch):
    monkeypatch.setattr(bg, "send_event", lambda *a: None)
    monkeypatch.setattr(bg, "_note", lambda *a, **k: None)
    api, shown = _api(bg, {"h": "main"})
    ending = SimpleNamespace(id="end", name="Ending", kind="show")
    api.col.scenes.append(ending)
    bloom = bg.find_bloom(api, "", ("end", "outro"))
    assert bloom is ending
    bg._remember(api, bg._end_back, bloom)
    api.bloom_show({"bloom": bloom.id})
    assert shown[-1] == {"h": "end"}
    bg.GUARD.finish("wait", 90.0, 0.0)
    bg.stop_ending(api)
    assert shown[-1] == {"h": "main"} and not bg._end_back


def test_switching_to_the_ending_yourself_starts_the_ending_now(bg, monkeypatch):
    """User 2026-12-08: "if i decide to end the stream before the timer finishes" the ad, raid and offline still
    run, as StreamBridge's guard hands off when you open the ending scene yourself."""
    monkeypatch.setattr(bg, "send_event", lambda *a: None)
    monkeypatch.setattr(bg, "_note", lambda *a, **k: None)
    api, shown = _api(bg, {"h": "main"})
    ending = SimpleNamespace(id="end", name="Ending", kind="show")
    api.col.scenes.append(ending)
    s, g = {"every": 0, "limit": 240, "end_warn": 15}, bg.GUARD
    g.tick(s, 0.0, 1)
    assert not bg.ending_by_hand(api, s, True, 10 * M)  # Main on air: nothing
    api.col.active_scenes = {"h": "end"}  # you switch to the Ending at 30 minutes
    assert bg.ending_by_hand(api, s, True, 30 * M)
    assert kinds(g.tick(s, 0.0, 30 * M + 1)) == ["end"]  # no "in 0 minutes" warning first
    assert bg._end_back == {"h": "main"}
    assert not bg.ending_by_hand(api, s, True, 30 * M + 2)  # still on: once
    api.col.active_scenes = {"h": "main"}
    bg.ending_by_hand(api, s, True, 31 * M)
    api.col.active_scenes = {"h": "end"}
    assert not bg.ending_by_hand(api, s, True, 32 * M)  # the ending already ran
    g.tick(s, None, 33 * M)
    api.col.active_scenes = {"h": "main"}
    assert not bg.ending_by_hand(api, s, False, 34 * M)  # off air: never


def test_goodbyes_put_just_chatting_on_before_the_ending(bg, monkeypatch):
    """User 2026-12-17: "when 3 mins left it switch to just chatting and then after it ends switch to ending
    sequence? so the user can start saying is good byes"."""
    monkeypatch.setattr(bg, "send_event", lambda *a: None)
    notes = []
    monkeypatch.setattr(bg, "_note", lambda api, title, *a, **k: notes.append(title))
    g, s = bg.GUARD, {**bg.BreakGuardSource.defaults, "every": 0, "limit": 60, "end_warn": 15}
    g.tick(s, 0.0, 1)
    assert kinds(g.tick(s, 0.0, 45 * M)) == ["end_soon"]
    assert kinds(g.tick(s, 0.0, 56 * M)) == []
    assert kinds(g.tick(s, 0.0, 57 * M)) == ["goodbye"]  # 3 minutes left
    assert kinds(g.tick(s, 0.0, 58 * M)) == []  # once
    assert kinds(g.tick(s, 0.0, 60 * M)) == ["end"]
    g.later(3600, 60 * M + 5, end=True)  # One more hour: the goodbye comes again before the new limit
    assert kinds(g.tick(s, 0.0, 105 * M + 5)) == ["end_soon"]
    assert kinds(g.tick(s, 0.0, 117 * M + 5)) == ["goodbye"]

    api, shown = _api(bg, {"h": "main"})
    chatting = SimpleNamespace(id="jc", name="Just Chatting", kind="show")
    api.col.scenes.append(chatting)
    assert bg.say_goodbye(api, s) and shown[-1] == {"h": "jc"} and notes == ["Time for goodbyes"]
    api.col.active_scenes = {"h": "jc"}
    assert not bg.say_goodbye(api, s)  # already on: nothing
    api.col.scenes.remove(chatting)
    api.col.active_scenes = {"h": "main"}
    assert not bg.say_goodbye(api, s)  # none found: what's on stays on


def test_a_break_running_holds_the_goodbye_until_its_over(bg):
    g, s = bg.GUARD, {"every": 0, "limit": 60, "end_warn": 15, "goodbye_minutes": 3}
    g.tick(s, 0.0, 1)
    g.start(s, 55 * M, 4 * M)  # a break by hand to 59 minutes
    assert "goodbye" not in kinds(g.tick(s, 0.0, 57 * M))
    assert kinds(g.tick(s, 0.0, 59 * M)) == ["break_end", "goodbye"]
    assert bg.goodbye_s({"goodbye_minutes": 0}) == 0 and bg.goodbye_s({}) == 180


def test_a_short_stream_limit_is_kept_as_set(bg):
    # (Dew, build 19) the field took 10 minutes, but the guard quietly used 30
    assert bg.limit_s({"limit": 10}) == 600
    assert bg.limit_s({"limit": 0}) == 0
    assert bg.limit_s({"limit": 5000}) == 1440 * 60


def test_pause_holds_every_clock_until_resumed():
    """User 2026-12-23 "the ability to pause [the break and end guard] and resume it back incase i am doing
    something": paused, no break or limit comes; Resume moves them all on by the time paused."""
    from sprigcast.store import break_guard as bg

    g = bg.Guard()
    s = {"every": 60, "first_break": 60, "warn": 5, "break": 5, "limit": 240}
    g.tick(s, 0.0, 0.0)
    nxt, end = g.next_break, g.end_at
    assert g.pause(100.0) and not g.pause(101.0)
    assert g.tick(s, 0.0, nxt + 10) == []  # nothing comes while paused
    assert g.answer(nxt + 10)["paused"] and g.answer(nxt + 10)["nextBreakIn"] == round(nxt - 100)
    assert g.resume(700.0) and not g.resume(701.0)
    assert g.next_break == nxt + 600 and g.end_at == end + 600
    g.tick(s, None, 800.0)
    g.tick(s, 1000.0, 1000.0)
    assert g.paused_at is None


def test_pause_menu_and_hotkey_say_what_happened(monkeypatch):
    from types import SimpleNamespace

    from sprigcast.store import break_guard as bg

    g = bg.Guard()
    monkeypatch.setattr(bg, "GUARD", g)
    monkeypatch.setattr(bg, "_settings", lambda api: {})
    found = []
    bg._menu(None, SimpleNamespace(kind=bg.KIND), lambda label, fn: found.append(label))
    assert "Pause Guard" not in found  # off air: nothing to pause
    assert "only runs while you're live" in bg._run_hotkey(None, "break:pause")
    g.tick({}, 0.0, 0.0)
    assert "paused" in bg._run_hotkey(None, "break:pause")
    found.clear()
    bg._menu(None, SimpleNamespace(kind=bg.KIND), lambda label, fn: found.append(label))
    assert "Resume Guard" in found
    assert "resumed" in bg._run_hotkey(None, "break:pause")


def test_a_test_only_stream_asks_for_no_ads_and_says_nothing(bg, monkeypatch):
    """Dew 2026-12-23: a Test Only stream's break asked Twitch for a real ad."""
    from sprigcast import community
    from sprigcast.output import twitch_auth

    lines = []
    monkeypatch.setattr(community, "say", lines.append)
    monkeypatch.setattr(twitch_auth, "connected_account", lambda: "me")
    plugin_hooks.output_changed("stream", 1.0)
    plugin_hooks.viewers_changed(False)
    assert not bg._twitch_live(None)
    bg._chat({"end_chat": True, "raid_words": "Off to a friend!"}, "raid_words")
    assert lines == []
    plugin_hooks.viewers_changed(True)
    bg._chat({"end_chat": True, "raid_words": "Off to a friend!"}, "raid_words")
    assert lines == ["Off to a friend!"]


def test_every_notice_says_whose_it_is_and_offers_to_go_on(bg, monkeypatch):
    """User's live 2026-12-31: the stream limit's notice was taken for Streamer Punishments'."""
    monkeypatch.setattr(bg, "send_event", lambda *a: None)
    monkeypatch.setattr(bg, "_twitch_live", lambda api: False)
    api, _shown = _api(bg, {"h": "main"})
    told, gone = [], []
    api.host._saved_note = lambda title, folder=None, **k: told.append((title, k))
    api.host.saved_note = SimpleNamespace(let_go=gone.append)
    api.col.sources[0].settings = {"every": 0, "limit": 60, "end_warn": 15, "goodbye_minutes": 0}
    clock = [1000.0]
    monkeypatch.setattr(bg.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(bg, "output_since", lambda what: 1000.0)
    bg.look_now(api)
    assert not told
    clock[0] += 45 * M
    bg.look_now(api)
    title, more = told[-1]
    assert title == f"Your stream limit is at {bg.clock_at(15 * M)}"
    assert more["detail"] == "Break & End Guard: Your stream then ends by itself, everywhere."
    assert more["link"] == "One More Hour"
    more["on_click"]()
    assert bg.GUARD.answer(clock[0])["endIn"] == 75 * M
    clock[0] += 75 * M
    bg.look_now(api)
    title, more = told[-1]
    assert title == "Your stream is ending" and more["link"] == "Stay Live" and more["ms"] == 90000
    assert more["detail"].startswith("Break & End Guard: Every place goes offline at about ")
    more["on_click"]()
    assert bg.GUARD.finish_step == "stopped" and told[-1][0] == "Staying live"


def test_a_break_that_starts_by_itself_says_why_the_picture_changed(bg, monkeypatch):
    monkeypatch.setattr(bg, "send_event", lambda *a: None)
    monkeypatch.setattr(bg, "_twitch_live", lambda api: True)
    monkeypatch.setattr(bg, "run_ad", lambda *a: None)
    api, shown = _api(bg, {"h": "main"})
    told, gone = [], []
    api.host._saved_note = lambda title, folder=None, **k: told.append((title, k))
    api.host.saved_note = SimpleNamespace(let_go=gone.append)
    bg.begin_break(api, {}, 3)
    assert not told  # you started it: nothing to explain
    bg.finish_break(api, {})
    bg.begin_break(api, {}, 3, by_itself=True)
    title, more = told[-1]
    assert title == "Your break started" and more["ms"] == 180000 and more["link"] == "End the Break"
    assert more["detail"].startswith("Break & End Guard: Be right back (break) is on until ")
    assert more["detail"].endswith("and Twitch is asked for an ad.")
    more["on_click"]()
    assert shown[-1] == {"h": "main"} and gone == ["Your break started"]
