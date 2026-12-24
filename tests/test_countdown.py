"""The Countdown store plugin and SprigCast's clock card: boxes that hug the card, and stay put on the canvas."""

import sys
import time

import pytest

from sprigcast import plugin_hooks
from sprigcast.control.native import ApiError, NativeApi
from sprigcast.core.scene import CARD_W, SceneItem, SourceConfig
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")

from test_control_api import _collection  # noqa: E402
from test_store_effects import Host, added, app  # noqa: E402,F401


@pytest.fixture
def countdown(added):
    added("countdown")
    return sys.modules["sprigcast_plugin_countdown"]


def _api(settings, name="Countdown"):
    col = _collection()
    col.sources.append(SourceConfig(id="cd-1", kind="countdown", name=name, settings=settings))
    host = Host(col)
    return col, host, NativeApi(host)


def test_its_only_there_once_added():
    assert "countdown" not in known_kinds()
    assert "countdown.start" not in NativeApi(Host(_collection())).all_actions()


def test_it_counts_down_ends_and_its_vine_shrinks(countdown):
    s = {"minutes": 5.0, "done_text": "Starting now"}
    read = countdown.reading(s, now=0.0)
    assert read["text"] == "5:00" and read["vine"] == 1.0 and not read["counting"]
    s = countdown.started(s, 100.0)
    half = countdown.reading(s, now=250.0)
    assert half["text"] == "2:30" and half["vine"] == pytest.approx(0.5) and half["counting"]
    assert countdown.reading(s, now=399.5)["text"] == "0:01"
    done = countdown.reading(s, now=400.0)
    assert done["done"] and done["text"] == "Starting now"
    s = countdown.added(s, 60, 400.0)
    assert countdown.reading(s, now=400.0)["text"] == "1:00"
    assert countdown.started(countdown.paused(s, 430.0), 900.0)["run_since"] == 900.0


def test_one_time_in_seconds_and_old_countdowns_carry_over(countdown):
    """User 2026-12-02: Until is gone and the Time is one H:M:S value, kept as seconds."""
    assert countdown.seconds_of({"seconds": 90.0}) == 90.0
    assert countdown.seconds_of({"minutes": 2.0}) == 120.0  # saved before: its minutes, in seconds
    assert countdown.seconds_of({"seconds": 45.0, "minutes": 9.0}) == 45.0  # the pop-up's seconds win
    assert "until" not in countdown.CountdownSource.defaults
    read = countdown.reading({"until": "8:30 PM", "minutes": 2.0}, now=0.0)  # an old Until is left unread
    assert read["text"] == "2:00" and not read["problem"] and read["vine"] is not None


def test_its_box_is_the_card_and_stays_put_while_it_counts(countdown, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(countdown.time, "time", lambda: now[0])
    cls = countdown.CountdownSource
    source = create_source("countdown", "cd", countdown.started({**cls.defaults, "seconds": 600.0}, 1000.0))
    first = source.video_frame()
    w, h = source.size
    assert h == 220 and first.shape == (220, w, 4)
    assert first[:, :8, 3].any() and first[:, -8:, 3].any()  # the card reaches both sides of its box
    assert first[:, :, 3].any()  # (Dew, 0.6 test build 2) the overlay family's card fills its box
    now[0] = 1000.4
    assert source.video_frame() is None  # the same second: nothing drawn
    for t in (1001.0, 1500.0, 1599.0):  # 9:59 has a digit less than 10:00: the box keeps the room
        now[0] = t
        assert source.video_frame() is not None
        assert source.size == (w, h)
    five = create_source("countdown", "cd5", {**cls.defaults, "seconds": 300.0})
    five.video_frame()
    assert five.size == (w, h)  # the box holds the Done text too: it never changes size (user 2026-12-07)


def test_apps_hotkeys_and_right_click(countdown, monkeypatch):
    from sprigcast.app import hotkeys  # noqa: F401  (the hotkey list reads plugin entries)

    now = [5000.0]
    monkeypatch.setattr(countdown.time, "time", lambda: now[0])
    col, host, api = _api({"minutes": 5.0})
    events = []
    api.plugin_event = lambda name, data: events.append(name)
    assert api.run("countdown.get", {})["text"] == "5:00"
    assert api.run("countdown.start", {})["running"] and "countdown" in host.commits
    now[0] += 61
    assert api.run("countdown.pause", {})["text"] == "3:59"
    assert api.run("countdown.add", {"seconds": "60"})["text"] == "4:59"
    assert api.run("countdown.reset", {"source": "Countdown"})["text"] == "5:00"
    assert api.run("countdown.start", {"minutes": 10})["text"] == "10:00"
    assert events and set(events) == {"countdown.changed"}
    with pytest.raises(ApiError):
        api.run("countdown.start", {"minutes": 0})
    with pytest.raises(ApiError):
        api.run("countdown.start", {"source": "Cam"})  # not a countdown
    with pytest.raises(ApiError) as err:
        NativeApi(Host(_collection())).run("countdown.start", {})
    assert err.value.code == "not_found"

    ids = [hid for hid, _ in plugin_hooks.hotkey_actions(col)]
    assert {"plugin:countdown:toggle", "plugin:countdown:reset", "plugin:countdown:add"} <= set(ids)
    assert plugin_hooks.run_hotkey(api, "plugin:countdown:toggle")
    entries = []
    plugin_hooks.fill_item_menu(api, col.source("cd-1"), lambda label, fn: entries.append(label))
    assert entries == ["Start", "Reset", "Add a minute"]  # the hotkey paused it


def test_it_starts_over_when_it_comes_on_screen_and_says_when_it_ends(countdown, monkeypatch):
    asked, done = [], []
    signal = lambda out: type("S", (), {"emit": lambda self, i: out.append(i)})()  # noqa: E731
    monkeypatch.setattr(countdown, "_UI", type("Ui", (), {"restart": signal(asked), "finished": signal(done)})())
    source = create_source("countdown", "cd", {"minutes": 1.0, "live_only": False})
    source.start()
    assert asked == ["cd"] and source.video_frame() is None  # waits for the fresh start
    source.update({**source.settings, "run_since": time.time() - 61})
    source.video_frame()
    assert done == []  # already done when it first drew: not "just ended"
    source.update({**source.settings, "run_since": time.time() - 30})
    source.video_frame()
    source.update({**source.settings, "run_since": time.time() - 61})
    source.video_frame()
    assert done == ["cd"]


def test_a_card_from_before_keeps_its_place_on_the_canvas():
    """Local time's card sat at the right of a 640-wide box: with the box now the card, its right edge stays."""
    from sprigcast.core import source as source_mod

    class Clock:
        card_box = (640, "right")

    class Timer:
        card_box = (640, "left")

    col = _collection()
    canvas = col.canvases[0]
    canvas.width, canvas.height = 1920, 1080
    col.sources += [SourceConfig(id="lt", kind="x_clock", name="a"), SourceConfig(id="st", kind="x_timer", name="b"),
                    SourceConfig(id="new", kind="x_clock", name="c", settings={CARD_W: 603.0})]
    scene = next(s for s in col.scenes if s.canvas == canvas.id)
    lt = SceneItem(source="lt", x=canvas.width - 50 - 640 * 0.5, y=20, scale=0.5)
    st = SceneItem(source="st", x=30, y=20, scale=0.5)
    new = SceneItem(source="new", x=canvas.width / 2 - 603 * 0.25, y=500, scale=0.5)
    scene.items += [lt, st, new]
    real = source_mod.source_class
    try:
        source_mod.source_class = lambda kind: {"x_clock": Clock, "x_timer": Timer}.get(kind) or real(kind)
        moved, touched = col.keep_cards_put({"lt": (603, 220), "st": (416, 220), "new": (603, 220)})
        assert moved and {c.id for c in touched} == {"lt", "st"}
        assert lt.x + 603 * 0.5 == pytest.approx(canvas.width - 50)  # right edge kept
        assert st.x == 30  # left edge kept
        assert col.source("lt").settings[CARD_W] == 603
        assert col.keep_cards_put({"lt": (603, 220), "st": (416, 220), "new": (603, 220)}) == (False, [])
        middle = new.x + 603 * 0.25
        moved, _ = col.keep_cards_put({"new": (703, 220)})  # a setting made it wider: in the middle, it grows both ways
        assert moved and new.x + 703 * 0.25 == pytest.approx(middle)
        moved, touched = col.keep_cards_put({"st": (500, 220)})  # on the left: only its width is noted
        assert not moved and [c.id for c in touched] == ["st"] and st.x == 30
    finally:
        source_mod.source_class = real


def test_adding_one_notes_the_width_it_was_laid_out_for(countdown):
    col = _collection()
    col.sources.append(SourceConfig(id="c", kind="countdown", name="Countdown"))
    col.own_sprig(col.scene("chat-h"), "c", countdown.CountdownSource.own_sprig, "Countdown", "top_left")
    assert col.source("c").settings[CARD_W] == countdown.W


def test_the_cards_start_as_wide_as_they_draw(countdown, added):
    """own_sprig (where a new card is placed) matches the box the card draws, so it starts snug in its corner."""
    added("local_time")
    added("stream_timer")
    lt, st = sys.modules["sprigcast_plugin_local_time"], sys.modules["sprigcast_plugin_stream_timer"]
    for kind, cls in (("countdown", countdown.CountdownSource), ("local_time", lt.LocalTimeSource),
                      ("stream_timer", st.StreamTimerSource)):
        source = create_source(kind, "x", dict(cls.defaults))
        source.video_frame()
        assert abs(source.size[0] - cls.own_sprig[0]) <= 2, (kind, source.size)


def test_countdowns_made_before_are_the_card_too(countdown):
    """Version 1's kind (countdown_timer) and the old example's (countdown, with its text settings) both draw the card."""
    from sprigcast.core.source import source_class

    assert source_class("countdown").label == "Countdown" and source_class("countdown_timer").label == ""  # not listed twice
    old_example = {"text": "", "minutes": 5, "label": "Starting in ", "font": "segoeui.ttf", "size": 72, "outline": True}
    for kind, settings in (("countdown", old_example), ("countdown_timer", {"minutes": 5.0})):
        source = create_source(kind, "x", settings)
        frame = source.video_frame()
        assert frame is not None and frame.shape[:2] == (220, source.size[0]), kind
    col, host, api = _api({"minutes": 5.0})
    col.source("cd-1").kind = "countdown_timer"
    assert api.run("countdown.get", {})["text"] == "5:00"


def test_a_done_text_is_shown_whole(countdown):
    """PC check 2026-11-19: "Starting now" showed as "Starting no…" (the box was measured with the vine's smaller
    words, the card painted without it, and a font isn't exactly as wide as its size says)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetricsF

    seen = []
    real = QFontMetricsF.elidedText
    try:
        QFontMetricsF.elidedText = lambda self, text, mode, width, *a: seen.append(real(self, text, mode, width)) or seen[-1]
        for done_text in ("Starting now", "Be right back", "Go", "We are starting the stream now"):
            for extra in ({}, {"text_scale": 140}, {"vine": False}, {"label": ""}):
                settings = {**countdown.CountdownSource.defaults, "done_text": done_text, **extra}
                image = countdown.paint_fitted(done_text, "", settings, False, None, bool(settings["vine"]))
                assert image.width() <= 1400
    finally:
        QFontMetricsF.elidedText = real
    assert not [t for t in seen if "…" in t], seen  # (the medallion card fits its words: it never asks for a cut)
    assert Qt is not None


def test_with_two_countdowns_apps_work_on_the_one_on_air(countdown, monkeypatch):
    """PC check 2026-11-19: with "FT countdown" off air and "CD check" on air, every answer was about FT countdown."""
    now = [5000.0]
    monkeypatch.setattr(countdown.time, "time", lambda: now[0])
    col, host, api = _api({"minutes": 5.0}, name="FT countdown")  # in no bloom: off air
    col.sources.append(SourceConfig(id="cd-2", kind="countdown", name="CD check", settings={"minutes": 2.0}))
    col.scene("p-frame").items.append(SceneItem(source="cd-2"))  # in a sprig of the bloom on air
    events = []
    api.plugin_event = lambda name, data: events.append((name, data["source"]))
    assert countdown.on_air_ids(col) >= {"cd-2", "cam"} and "cd-1" not in countdown.on_air_ids(col)

    out = api.run("countdown.start", {})
    assert out["source"] == "CD check" and out["sources"] == ["CD check"] and out["text"] == "2:00"
    assert not countdown.running(col.source("cd-1").settings)  # the one off air is left alone
    now[0] += 30
    assert api.run("countdown.get", {})["source"] == "CD check" and api.run("countdown.get", {})["text"] == "1:30"
    assert api.run("countdown.pause", {})["text"] == "1:30"
    assert events == [("countdown.changed", "CD check")] * 2
    assert plugin_hooks.run_hotkey(api, "plugin:countdown:toggle") and countdown.running(col.source("cd-2").settings)
    out = api.run("countdown.get", {"source": "FT countdown"})  # one by name, on air or not
    assert out["source"] == "FT countdown" and out["text"] == "5:00" and out["sources"] == ["FT countdown"]

    col.scene("p-frame").items[-1].visible = False  # its eye off: none on air, so every one, as before
    out = api.run("countdown.reset", {})
    assert out["sources"] == ["FT countdown", "CD check"] and out["source"] == "FT countdown"
    col.scene("p-frame").items[-1].visible = True
    col.active_scenes = {"horizontal": "brb-h", "vertical": "brb-v"}  # another bloom on air
    assert api.run("countdown.get", {})["source"] == "FT countdown"


def test_at_zero_it_goes_to_the_chosen_bloom_while_live(countdown):
    from sprigcast import plugin_hooks

    class Api:
        def __init__(self):
            self.ran = []

        def run(self, name, data):
            self.ran.append((name, data))
            return {}

    waits = []
    settings = {**countdown.CountdownSource.defaults, "at_zero_bloom": "Just Chatting", "at_zero_wait": 3}
    api = Api()
    assert not countdown.at_zero(api, settings, later=lambda ms, fn: waits.append((ms, fn)))  # off stream: stays put
    plugin_hooks.output_changed("stream", 1.0)
    try:
        assert countdown.at_zero(api, settings, later=lambda ms, fn: waits.append((ms, fn)))
        assert api.ran == [] and waits[0][0] == 3000
        waits[0][1]()
        assert api.ran == [("bloom.show", {"bloom": "Just Chatting"})]
        assert not countdown.at_zero(api, {**settings, "at_zero_bloom": ""})  # none chosen: nothing happens
    finally:
        plugin_hooks.output_changed("stream", None)
    assert countdown.at_zero(api, {**settings, "at_zero_live_only": False, "at_zero_wait": 0})
    assert api.ran[-1] == ("bloom.show", {"bloom": "Just Chatting"})


def test_it_only_counts_while_live(countdown, monkeypatch):
    """User 2026-12-07: "it should never start when i am offline only when i am live"; going live starts it over."""
    live = [None]
    monkeypatch.setattr(countdown, "output_since", lambda kind: live[0])
    asked, stopped = [], []
    signal = lambda out: type("S", (), {"emit": lambda self, i: out.append(i)})()  # noqa: E731
    monkeypatch.setattr(countdown, "_UI", type("Ui", (), {"restart": signal(asked), "stop": signal(stopped),
                                                          "finished": signal([])})())
    source = create_source("countdown", "cd", dict(countdown.CountdownSource.defaults))
    source.start()
    assert asked == [] and source.video_frame() is not None  # offline: shown at its whole Time, not started
    assert countdown.reading(source.settings)["text"] == "5:00" and stopped == ["cd"]
    source.video_frame()
    assert stopped == ["cd"] and asked == []  # still offline: asked once only
    live[0] = 1.0
    assert source.video_frame() is None and asked == ["cd"]  # went live: starts over from the set Time
    live[0] = None
    source.video_frame()
    assert stopped == ["cd", "cd"]  # stream ended: back to its whole Time


def test_it_starts_two_seconds_after_going_live(countdown, monkeypatch):
    """User 2026-12-08: "only start when the stream goes live and 2 seconds after it goes live the countdown begins"."""
    import time

    live = [None]
    monkeypatch.setattr(countdown, "output_since", lambda kind: live[0])
    asked, stopped = [], []
    signal = lambda out: type("S", (), {"emit": lambda self, i: out.append(i)})()  # noqa: E731
    monkeypatch.setattr(countdown, "_UI", type("Ui", (), {"restart": signal(asked), "stop": signal(stopped),
                                                          "finished": signal([])})())
    source = create_source("countdown", "cd", dict(countdown.CountdownSource.defaults))
    source.start()
    source.video_frame()
    live[0] = time.monotonic()  # just went live
    source.video_frame()
    assert asked == []  # not yet: still showing its whole Time
    live[0] = time.monotonic() - countdown.LIVE_DELAY - 0.1
    source.video_frame()
    assert asked == ["cd"]  # 2 seconds in: it starts
