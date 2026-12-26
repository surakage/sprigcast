"""The News ticker store plugin (user, 2026-12-04): a thin bar that scrolls the streamer's own messages, like a TV
news crawl. Drawn once per change; each frame only slides the pictures along."""

import math
import sys
from concurrent.futures import Future
from types import SimpleNamespace

import numpy as np
import pytest

from sprigcast import plugin_store
from sprigcast.core import drawn
from sprigcast.core.source import create_source, known_kinds

pytest.importorskip("PySide6.QtWidgets")


def _now(job, *args):
    done = Future()
    done.set_result(job(*args))
    return done


@pytest.fixture
def tk(tmp_path):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    plugin = next(p for p in plugin_store.catalog() if p.id == "ticker")
    assert plugin_store.install(tmp_path / "plugins", plugin) is None
    module = sys.modules["sprigcast_plugin_ticker"]
    module.run_job = _now
    yield module
    plugin_store.remove(tmp_path / "plugins", "ticker")
    assert "ticker" not in known_kinds()


def test_messages_one_a_line(tk):
    s = {"messages": "  Hello   there \n\nNo stream Friday\n" + "x" * 400}
    got = tk.messages(s)
    assert got[:2] == ["Hello there", "No stream Friday"] and len(got[2]) == tk.MOST_LETTERS and got[2][-1] == "…"
    assert tk.shown({**s, "off": ["no STREAM friday"]}) == ["Hello there", got[2]]
    assert len(tk.messages({"messages": "\n".join(str(i) for i in range(50))})) == tk.MOST_MESSAGES
    assert tk.bar_height({"bar_height": 999}) == tk.MOST_H and tk.bar_height({"bar_height": "x"}) == tk.BAR_H
    assert tk.speed({"speed": 0}) == tk.SPEED_PX and tk.speed({"speed": "nan"}) == 4 * tk.SPEED_PX


def test_drawn_once_then_only_slides(tk, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(tk.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(drawn, "ENGINE", False)
    calls = []
    real = tk.draw
    monkeypatch.setattr(tk, "draw", lambda *a: calls.append(1) or real(*a))
    source = create_source("ticker", "t", {"messages": "One\nTwo", "bar_height": 56})
    assert source.size == (tk.W, 56)
    first = source.video_frame()
    assert first.shape == (56, tk.W, 4) and first[..., 3].any()
    assert source.video_frame() is None  # hasn't moved
    now[0] += 0.5
    moved = source.video_frame()
    assert moved is not None and not np.array_equal(moved, first)
    bar = source._bar
    r0, r1 = bar.room
    assert np.array_equal(moved[:, :r0], first[:, :r0])  # the label stays put
    now[0] += 0.5
    source.video_frame()
    assert len(calls) == 1  # drawn once; every frame since only slid it
    source.update({**source.settings, "speed": 10})  # the same words: not drawn again
    now[0] += 0.5
    source.video_frame()
    assert len(calls) == 1
    source.update({**source.settings, "messages": "Three"})
    now[0] += 0.5
    source.video_frame()
    assert len(calls) == 2


def test_slides_round_and_round(tk):
    bar = tk.draw({**tk.TickerSource.defaults, "messages": "Hi\nThere"})
    r0, r1 = bar.room
    assert bar.period == sum(p.shape[1] for p in bar.pieces) > 0
    for slid in (0, 7, bar.period - 1, bar.period, 5 * bar.period + 3):
        shown = tk.places(bar, slid)
        covered = sum(c1 - c0 for _, _, c0, c1 in shown)
        assert covered == r1 - r0  # the room is always full, never past its edges
        assert all(r0 <= x and x + (c1 - c0) <= r1 for _, x, c0, c1 in shown)
    assert np.array_equal(tk.frame(bar, 3), tk.frame(bar, 3 + bar.period))


def test_engine_gets_a_list(tk, monkeypatch):
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "MARQUEE", False)  # (an engine that can't slide: a list every frame)
    source = create_source("ticker", "t", {"messages": "Hello"})
    d = source.video_frame()
    assert isinstance(d, drawn.Drawn)
    items = d.items()
    assert items[0][0] == "ticker:t:bar" and len(items) >= 2
    bar = source._bar
    k = bar.width / tk.W
    for key, image, x, y, w, h, turn, crop, opacity in items[1:]:
        assert x * k >= bar.room[0] - 0.01 and (x + w) * k <= bar.room[1] + 0.01 and turn == 0


def test_no_messages_hides_the_bar(tk, monkeypatch):
    monkeypatch.setattr(drawn, "ENGINE", False)
    source = create_source("ticker", "t", {"messages": ""})
    assert not source.video_frame()[..., 3].any() and "add a message" in source.status
    assert source.video_frame() is None
    source.update({"messages": "A", "off": ["a"]})
    assert not source.video_frame()[..., 3].any() and "off" in source.status


class _Host:
    def __init__(self):
        self.saved = []

    def commit_settings(self, sources):
        self.saved.append([s.id for s in sources])


def _api(*settings):
    sources = [SimpleNamespace(id=f"t{i}", name=f"Ticker {i}", kind="ticker", settings=dict(s))
               for i, s in enumerate(settings, 1)]
    return SimpleNamespace(col=SimpleNamespace(sources=sources), host=_Host()), sources


def test_api_turns_messages_on_and_off(tk):
    from sprigcast.control.native import _PLUGIN_ACTIONS, ApiError

    run = lambda name, api, data: _PLUGIN_ACTIONS[name].run(api, data)  # noqa: E731
    api, (t1,) = _api({"messages": "No stream Friday\nFollow on X\nNew emotes"})
    out = run("ticker.hide", api, {"number": 2})
    assert [m["on"] for m in out["messages"]] == [True, False, True] and api.host.saved == [["t1"]]
    assert tk.shown(t1.settings) == ["No stream Friday", "New emotes"]
    assert run("ticker.toggle", api, {"text": "follow on x"})["messages"][1]["on"] is True
    run("ticker.hide", api, {"text": "emotes"})  # a part of one message's words
    assert run("ticker.get", api, {})["messages"][2] == {"number": 3, "text": "New emotes", "on": False}
    assert run("ticker.show", api, {"number": "3"})["messages"][2]["on"] is True
    with pytest.raises(ApiError):
        run("ticker.hide", api, {"number": 9})
    with pytest.raises(ApiError):
        run("ticker.hide", api, {"text": "o"})  # in more than one
    with pytest.raises(ApiError):
        run("ticker.hide", api, {})
    run("ticker.hide", api, {"number": 1})
    out = run("ticker.add", api, {"text": "Raid  incoming!"})
    assert out["messages"][-1] == {"number": 4, "text": "Raid incoming!", "on": True}
    out = run("ticker.remove", api, {"number": 1})
    assert [m["text"] for m in out["messages"]] == ["Follow on X", "New emotes", "Raid incoming!"]
    assert t1.settings["off"] == []  # a removed message is forgotten
    out = run("ticker.set", api, {"messages": ["A", "B"]})
    assert [m["text"] for m in out["messages"]] == ["A", "B"]
    empty, _ = _api()
    with pytest.raises(ApiError):
        run("ticker.get", empty, {})


def test_api_works_on_every_ticker(tk):
    from sprigcast.control.native import _PLUGIN_ACTIONS

    api, (t1, t2) = _api({"messages": "Hello\nBye"}, {"messages": "Bye"})
    _PLUGIN_ACTIONS["ticker.hide"].run(api, {"text": "bye"})
    assert tk.shown(t1.settings) == ["Hello"] and tk.shown(t2.settings) == []


def test_starts_along_the_bottom_edge(tk):
    from sprigcast.core.scene import Canvas, _free_spot

    wide = _free_spot(Canvas(id="h", width=1920, height=1080), (tk.W, 56), "bottom_edge", None, None, [], "t")
    assert (wide.x, wide.y, wide.scale) == (0, 1080 - 56, 1.0)
    tall = _free_spot(Canvas(id="v", width=1080, height=1920), (tk.W, 56), "bottom_edge", None, None, [], "t")
    # (user 2026-12-17 vertical sweep) as tall as on the horizontal canvas, its right end cut at the canvas edge,
    # not squeezed into the width (32 px tall, words half size); (user 2026-12-25) a little taller, as cards are
    from sprigcast.core.scene import PORTRAIT_GROW

    assert tall.scale == pytest.approx(PORTRAIT_GROW) and tall.x == 0
    assert tall.crop == (0, 0, math.floor(tk.W - 1080 / tall.scale), 0)
    assert tall.y + 56 * tall.scale < 1920  # above a phone app's buttons


def test_an_engine_that_slides_gets_the_words_once(tk, monkeypatch):
    """Hemlock idea 2 (user 2026-12-10): the engine slides the words itself (Engine.source_marquee), so the ticker
    hands over one list when its words or look change, not one up to 60 times a second; and it shows the same as
    the list it made before, wherever the words have got to."""
    import time as clock

    now = [100.0]
    monkeypatch.setattr(tk.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(drawn, "ENGINE", True)
    monkeypatch.setattr(drawn, "MARQUEE", True)
    source = create_source("ticker", "t", {"messages": "Hello\nThere", "speed": 6})
    d = source.video_frame()
    assert isinstance(d, drawn.Marquee) and d.moving_from == 1 and d.items()[0][0] == "ticker:t:bar"
    for _ in range(5):
        now[0] += 0.3
        assert source.video_frame() is None  # the engine slides it: nothing more from Python
    bar = source._bar
    k = bar.width / tk.W
    assert d.px_per_s == pytest.approx(tk.speed(source.settings) * bar.detail / k)
    assert (d.clip_x0, d.clip_x1, d.period) == pytest.approx((bar.room[0] / k, bar.room[1] / k, bar.period / k))
    assert d.t0 == pytest.approx(clock.perf_counter(), abs=0.5)  # (the slide's start, on perf_counter's clock)
    for slid in (0, 37, bar.period + 5):  # where the old list had each piece, the slid one has it too
        moving = d.at(d.t0 + slid / (d.px_per_s * k)).items()[1:]
        expected = tk.listed(bar, slid, "ticker:t").items()[1:]
        assert len(moving) == len(expected)
        for got, want in zip(sorted(moving, key=lambda i: i[2]), sorted(expected, key=lambda i: i[2])):
            assert got[0] == want[0] and got[2] == pytest.approx(want[2], abs=1 / k + 0.01)
    source.update({**source.settings, "messages": "Three"})
    assert isinstance(source.video_frame(), drawn.Marquee)  # new words: a new list
